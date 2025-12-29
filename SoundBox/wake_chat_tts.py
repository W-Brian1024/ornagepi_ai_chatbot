#!/usr/bin/env python3
"""
极简语音助手 - 每次唤醒都是全新独立对话
功能：唤醒 → 停止当前任务 → 录音 → GPT → TTS → 播放
"""

import os
import threading
import queue
import time
import subprocess
import requests
import pyaudio
import wave

# 导入必要的库
from aip import AipSpeech
from openai import OpenAI
import snowboy.snowboydecoder as snowboydecoder

# ==================== 配置 ====================
WAKEUP_MODEL = "/home/orangepi/Desktop/code/SoundBox/snowboy/resources/snowboy.umdl"
SENSITIVITY = 0.90

# 百度ASR配置
BAIDU_APP_ID = 'xxxx'
BAIDU_API_KEY = 'xxxxx'
BAIDU_SECRET_KEY = 'xxxxxx'

# OpenAI配置
OPENAI_BASE_URL = "http://192.168.1.8:4000"
OPENAI_API_KEY = "sk-dummy"
OPENAI_MODEL = "qwen3-vl-8b"

# TTS配置
TTS_API_URL = "http://192.168.1.8:8100/tts"

# 音频参数
AUDIO_RATE = 16000
RECORD_DURATION = 2.5  # 录音时长(秒)

# ==================== 全局状态 ====================
text_queue = queue.Queue()        # TTS文本队列
player_process = None             # 当前播放进程
gpt_thread = None                 # GPT处理线程
tts_thread = None                 # TTS播放线程

# 控制标志
stop_flag = threading.Event()     # 停止所有任务
is_processing = False             # 是否正在处理
interrupted = False               # 程序中断标志

# 客户端实例
asr_client = None
openai_client = None

# ==================== 初始化函数 ====================
def init_clients():
    """初始化API客户端"""
    global asr_client, openai_client
    
    # 初始化百度ASR
    asr_client = AipSpeech(BAIDU_APP_ID, BAIDU_API_KEY, BAIDU_SECRET_KEY)
    
    # 初始化OpenAI
    openai_client = OpenAI(
        api_key=OPENAI_API_KEY,
        base_url=OPENAI_BASE_URL
    )
    
    print("✅ 客户端初始化完成")

# ==================== 音频录制 ====================
def record_audio(duration=RECORD_DURATION):
    """录制音频"""
    CHUNK = 1024
    FORMAT = pyaudio.paInt16
    CHANNELS = 1
    RATE = AUDIO_RATE
    
    try:
        p = pyaudio.PyAudio()
        stream = p.open(format=FORMAT, 
                       channels=CHANNELS,
                       rate=RATE, 
                       input=True,
                       frames_per_buffer=CHUNK)
        
        frames = []
        for _ in range(0, int(RATE / CHUNK * duration)):
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
        
        stream.stop_stream()
        stream.close()
        p.terminate()
        
        audio_data = b''.join(frames)
        print(f"🎤 录音完成: {len(audio_data)}字节")
        return audio_data
        
    except Exception as e:
        print(f"❌ 录音失败: {e}")
        return b''

# ==================== 语音识别 ====================
def speech_to_text(audio_data):
    """语音转文字"""
    if len(audio_data) < 1000:
        print("音频数据太短")
        return None
    
    try:
        result = asr_client.asr(
            audio_data, 
            'wav', 
            AUDIO_RATE,
            {'dev_pid': 1537, 'lan': 'zh'}
        )
        
        if result.get('err_no') == 0:
            text = str(result['result'][0]).strip()
            if text:
                print(f"✅ 识别结果: {text}")
                return text
        else:
            print(f"识别失败: {result.get('err_no')}")
            
    except Exception as e:
        print(f"ASR异常: {e}")
    
    return None

# ==================== GPT处理（无历史） ====================
def gpt_worker(question):
    """GPT处理工作线程 - 无历史记录"""
    global stop_flag, is_processing
    
    if not question:
        return
    
    print(f"🧠 开始处理: {question}")
    
    try:
        # 只发送当前问题，不带任何历史
        messages = [
            {"role": "system", "content": "你是一个有帮助的助手，回答必须使用中文"},
            {"role": "user", "content": question}
        ]
        
        # 流式获取响应
        response = openai_client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=messages,
            max_tokens=1000,
            stream=True,
            temperature=0.7
        )
        
        current_segment = ""
        
        for chunk in response:
            # 检查是否被停止
            if stop_flag.is_set():
                print("GPT处理被中断")
                return
            
            if chunk.choices[0].finish_reason:
                break
            
            delta = chunk.choices[0].delta.content
            if delta:
                current_segment += delta
                
                # 按句号分割
                if '。' in delta:
                    segments = current_segment.split("。")
                    for seg in segments[:-1]:
                        clean_seg = seg.strip()
                        if clean_seg and len(clean_seg) > 1:
                            # 添加到TTS队列
                            text_queue.put(clean_seg + "。")
                    current_segment = segments[-1]
        
        # 处理剩余文本
        if current_segment.strip():
            text_queue.put(current_segment.strip())
        
        print("✅ GPT处理完成")
        
    except Exception as e:
        print(f"GPT处理异常: {e}")
    finally:
        # 发送结束信号
        if not stop_flag.is_set():
            text_queue.put("")

# ==================== TTS播放 ====================
def tts_worker():
    """TTS播放工作线程"""
    global player_process, stop_flag, is_processing
    
    print("🔊 TTS线程启动")
    
    while not interrupted:
        # 检查是否被停止
        if stop_flag.is_set():
            time.sleep(0.01)
            continue
        
        try:
            # 获取文本（带超时以便检查停止标志）
            text = text_queue.get(timeout=0.05)
            
            # 空文本表示结束
            if text == "":
                continue
            
            # 清理文本
            clean_text = text.replace("*", "").replace("（", "").replace("）", "").strip()
            if len(clean_text) < 2:
                continue
            
            print(f"🔊 播放: {clean_text[:30]}...")
            
            # 获取TTS音频
            try:
                r = requests.post(TTS_API_URL, 
                                data={"text": clean_text, "speed": 1.0}, 
                                timeout=8)
                
                if r.status_code == 200:
                    # 保存临时文件
                    temp_file = "/tmp/tts_temp.wav"
                    with open(temp_file, "wb") as f:
                        f.write(r.content)
                    
                    # 停止之前的播放
                    if player_process:
                        try:
                            player_process.kill()
                        except:
                            pass
                    
                    # 播放音频（使用ffplay或aplay）
                    player_process = subprocess.Popen(
                        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", temp_file],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    
                    # 等待播放完成，同时检查停止标志
                    while player_process and player_process.poll() is None:
                        if stop_flag.is_set():
                            player_process.kill()
                            break
                        time.sleep(0.01)
                    
                    # 清理临时文件
                    try:
                        os.remove(temp_file)
                    except:
                        pass
                    
                else:
                    print(f"❌ TTS请求失败: {r.status_code}")
                    
            except requests.exceptions.Timeout:
                print("⏱️  TTS请求超时")
            except Exception as e:
                print(f"播放异常: {e}")
                
        except queue.Empty:
            continue
        except Exception as e:
            print(f"TTS worker异常: {e}")
    
    print("🔊 TTS线程停止")

# ==================== 停止所有任务 ====================
def stop_all_tasks():
    """停止所有正在进行的任务"""
    global player_process, stop_flag, is_processing
    
    print("⏹️  停止所有任务...")
    
    # 设置停止标志
    stop_flag.set()
    
    # 停止播放
    if player_process:
        try:
            player_process.kill()
        except:
            pass
        player_process = None
    
    # 清空TTS队列
    while not text_queue.empty():
        try:
            text_queue.get_nowait()
        except:
            break
    
    # 短暂等待确保停止
    time.sleep(0.05)
    
    # 重置停止标志
    stop_flag.clear()
    
    # 重置处理状态
    is_processing = False
    
    print("✅ 所有任务已停止")

# ==================== 唤醒回调 ====================
def wakeup_callback():
    """唤醒词检测回调 - 抢占式处理"""
    global gpt_thread, tts_thread, is_processing, stop_flag
    
    print(f"\n{'='*50}")
    print("🚨 唤醒词检测到！")
    print("="*50)
    
    # 1. 立即停止所有当前任务
    stop_all_tasks()
    
    # 2. 播放唤醒音效
    try:
        snowboydecoder.play_audio_file()
    except:
        pass
    
    # 3. 等待音效播放（非阻塞）
    time.sleep(0.1)
    
    # 4. 开始录音
    print("🎤 请说话...")
    audio_data = record_audio()
    
    # 5. 语音识别
    if audio_data:
        text = speech_to_text(audio_data)
        
        if text:
            # 设置处理状态
            is_processing = True
            
            # 6. 启动GPT处理线程
            gpt_thread = threading.Thread(
                target=gpt_worker,
                args=(text,),
                daemon=True
            )
            gpt_thread.start()
            
            # 7. 启动TTS播放线程（如果未运行）
            if tts_thread is None or not tts_thread.is_alive():
                tts_thread = threading.Thread(
                    target=tts_worker,
                    daemon=True
                )
                tts_thread.start()
        else:
            print("❌ 未识别到有效语音")
    else:
        print("❌ 录音失败")

def interrupt_check():
    """检查是否中断"""
    return interrupted

def signal_handler(sig, frame):
    """信号处理"""
    global interrupted
    interrupted = True
    stop_all_tasks()
    print("\n👋 程序退出")

# ==================== 主函数 ====================
def main():
    """主函数"""
    global interrupted
    
    # 设置信号处理
    import signal
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    # 初始化客户端
    init_clients()
    
    # 检查唤醒模型文件
    if not os.path.exists(WAKEUP_MODEL):
        print(f"❌ 唤醒模型文件不存在: {WAKEUP_MODEL}")
        return
    
    print("="*60)
    print("极简语音助手 - 抢占式唤醒版本")
    print("每次唤醒都是全新对话，无历史记录")
    print("="*60)
    print(f"唤醒模型: {WAKEUP_MODEL}")
    print(f"灵敏度: {SENSITIVITY}")
    print("正在监听唤醒词... (说'snowboy'唤醒)")
    print("按 Ctrl+C 退出")
    print("="*60)
    
    try:
        # 创建唤醒检测器
        detector = snowboydecoder.HotwordDetector(
            WAKEUP_MODEL,
            sensitivity=[SENSITIVITY]
        )
        
        # 开始检测
        detector.start(
            detected_callback=wakeup_callback,
            interrupt_check=interrupt_check,
            sleep_time=0.01
        )
        
    except KeyboardInterrupt:
        print("\n用户中断")
    except Exception as e:
        print(f"检测器错误: {e}")
    finally:
        # 清理资源
        interrupted = True
        stop_all_tasks()
        
        # 确保线程结束
        if tts_thread and tts_thread.is_alive():
            tts_thread.join(timeout=1)

if __name__ == "__main__":
    # 抑制ALSA警告
    import warnings
    warnings.filterwarnings("ignore")
    
    main()