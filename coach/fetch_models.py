"""Download the speech and embedding models into models/ (download only, nothing is executed)."""
import os
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ['MODELSCOPE_CACHE'] = os.path.join(ROOT, 'models', '.cache')
from modelscope import snapshot_download

MODELS = {
    'asr': 'iic/speech_seaco_paraformer_large_asr_nat-zh-cn-16k-common-vocab8404-pytorch',
    'vad': 'iic/speech_fsmn_vad_zh-cn-16k-common-pytorch',
    'punc': 'iic/punc_ct-transformer_zh-cn-common-vocab272727-pytorch',
    'embed': 'AI-ModelScope/bge-small-zh-v1.5',
    'spk': 'iic/speech_campplus_sv_zh-cn_16k-common',  # voiceprints for telling speakers apart
}


def fetch(item):
    if os.path.isdir(os.path.join(ROOT, 'models', item[0])) and len(os.listdir(os.path.join(ROOT, 'models', item[0]))) > 2:
        return
    name, repo = item
    snapshot_download(repo, local_dir=os.path.join(ROOT, 'models', name),
                      ignore_patterns=['pytorch_model.bin'] if name == 'embed' else None)
    print('done', name, flush=True)


if __name__ == '__main__':
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, MODELS.items()))
