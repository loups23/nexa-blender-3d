"""Ditto: un seul chargement, audio PCM -> images RGB en mémoire, aucun fichier de sortie."""
import queue
import cv2
import numpy as np
import stream_pipeline_online as ditto


class PhotoRenderer:
    fps, batch = 30, 5  # Ditto natif : 5 poses / 200 ms, adaptées à 6 images LiveKit.

    def __init__(self, path):
        self.frames = queue.Queue(24)
        frames = self.frames
        class Writer:
            def __init__(self, *_): pass
            def __call__(self, frame, fmt='rgb'): frames.put(np.ascontiguousarray(frame).copy(), timeout=12)
            def close(self): pass
        # Un processus isolé par appel, ce writer ne peut pas être partagé par deux visages.
        ditto.VideoWriterByImageIO = Writer
        self.sdk = ditto.StreamSDK('/opt/weights/ditto/ditto_cfg/v0.4_hubert_cfg_pytorch.pkl', '/opt/weights/ditto/ditto_pytorch')
        self.sdk.setup(path, '', max_size=512, online_mode=True, sampling_timesteps=8,
                       overlap_v2=self.sdk.audio2motion.lmdm.seq_frames-self.batch, drive_eye=True)
        self.history = np.zeros(1920, np.float32)
        self.sdk.run_chunk(np.zeros(6480, np.float32))  # init de la pose avant le premier bloc audible

    def render(self, samples):
        pcm = samples.astype(np.float32) / 32768.0
        self.sdk.run_chunk(np.concatenate((self.history, pcm, np.zeros(1360, np.float32))))
        self.history = pcm[-1920:]
        if self.sdk.worker_exception: raise RuntimeError('Rendu photo interrompu')
        poses = [self.frames.get(timeout=12) for _ in range(self.batch)]
        return [poses[0]] + [cv2.addWeighted(poses[i], (i+1)/5, poses[i+1], (4-i)/5, 0) for i in range(4)] + [poses[4]]

    def close(self):
        self.sdk.stop_event.set()
        for thread in self.sdk.thread_list: thread.join(timeout=1)