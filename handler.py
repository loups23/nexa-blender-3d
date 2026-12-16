# Serveur Blender MyTok pour RunPod Serverless : exécute le script bpy écrit par GPT-6.3 Astra,
# rend une image (Cycles GPU) et exporte la scène en .glb, renvoyés en base64.
import base64, os, subprocess, tempfile
import runpod

FOOTER = '''
import bpy
scene = bpy.context.scene
if scene.camera is None:
    bpy.ops.object.camera_add(location=(10, -10, 7), rotation=(1.1, 0, 0.785))
    scene.camera = bpy.context.object
scene.render.engine = 'CYCLES'
try:
    prefs = bpy.context.preferences.addons['cycles'].preferences
    prefs.compute_device_type = 'CUDA'
    prefs.get_devices()
    for d in prefs.devices: d.use = True
    scene.cycles.device = 'GPU'
except Exception as e:
    print('GPU indisponible, rendu CPU :', e)
scene.cycles.samples = int(os.environ.get('BLENDER_SAMPLES', '96'))
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1280, 720
scene.render.filepath = os.path.join(OUT, 'render.png')
bpy.ops.render.render(write_still=True)
bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, 'scene.glb'), export_format='GLB')
'''

def handler(job):
    script = str((job.get('input') or {}).get('script', ''))
    if not script.strip():
        return {'error': 'Script vide.'}
    with tempfile.TemporaryDirectory() as out:
        head = f"import bpy, os\nOUT = {out!r}\nbpy.ops.wm.read_factory_settings(use_empty=True)\n"
        path = os.path.join(out, 'job.py')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(head + script + '\n' + FOOTER)
        try:
            p = subprocess.run(['blender', '-b', '--factory-startup', '--python-exit-code', '1', '--python', path], capture_output=True, text=True, timeout=900)
        except subprocess.TimeoutExpired:
            return {'error': 'Rendu trop long (15 min).'}
        log = (p.stdout + p.stderr)[-4000:]
        png, glb = os.path.join(out, 'render.png'), os.path.join(out, 'scene.glb')
        if p.returncode != 0 or not os.path.exists(png):
            return {'error': 'Le script Blender a échoué.', 'log': log}
        read = lambda f: base64.b64encode(open(f, 'rb').read()).decode() if os.path.exists(f) else ''
        return {'image_b64': read(png), 'glb_b64': read(glb), 'log': log}

runpod.serverless.start({'handler': handler})