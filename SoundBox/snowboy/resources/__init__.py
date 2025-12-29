import os
RESOURCE_DIR = os.path.dirname(__file__)
def get_resource_path(path: str):
    return os.path.join(RESOURCE_DIR, path)

RESOURCE_FILE = get_resource_path("common.res")
DECODER_MODEL = get_resource_path("snowboy.umdl")
DETECT_DING = get_resource_path("ding.wav")
