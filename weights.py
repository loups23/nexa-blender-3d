"""Download only the four pinned upstream sets used by this image. No user-supplied model files."""
from huggingface_hub import snapshot_download

for repo, revision, path, patterns in [
    ('digital-avatar/ditto-talkinghead', 'e4a2f60328ee7c32af585ac4b3cce299e4c8e254', '/opt/weights/ditto', ['ditto_cfg/v0.4_hubert_cfg_pytorch.pkl', 'ditto_pytorch/**']),
    ('TMElyralab/MuseTalk', 'b32b9e5e6dcb70f4c9206ca35d094a6e9eec5975', '/opt/weights/muse', ['musetalkV15/*']),
    ('stabilityai/sd-vae-ft-mse', '31f26fdeee1355a5c34592e401dd41e45d25a493', '/opt/weights/vae', ['config.json', 'diffusion_pytorch_model.safetensors']),
    ('openai/whisper-tiny', '169d4a4341b33bc18d8881c4b69c2e104e1cc0af', '/opt/weights/whisper', ['config.json', 'preprocessor_config.json', 'model.safetensors']),
]:
    snapshot_download(repo_id=repo, revision=revision, local_dir=path, allow_patterns=patterns)