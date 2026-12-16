"""MuseTalk 1.5: boucle muette au repos, bouche uniquement pendant la parole. Pas de MP4 intermédiaire."""
import cv2
import numpy as np
import torch
from musetalk.models.vae import VAE
from musetalk.models.unet import UNet, PositionalEncoding
from musetalk.utils.audio_processor import AudioProcessor
from transformers import WhisperModel


class VideoRenderer:
    fps, batch = 30, 6  # 3200 échantillons à 16 kHz = 6 images à 30 Hz

    def __init__(self, path):
        self.frames, self.boxes, self.latents = [], [], {}
        cap = cv2.VideoCapture(path)
        source_fps = cap.get(cv2.CAP_PROP_FPS)
        if not 1 <= source_fps <= 120: raise ValueError('MP4 non pris en charge')
        self.source_fps, self.tick = source_fps, 0
        detector = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        box = None
        try:
            # Boucler au plus 8 s : mémoire bornée, même pour une longue vidéo.
            for i in range(min(480, max(1, int(source_fps * 8)))):
                ok, frame = cap.read()
                if not ok: break
                h, w = frame.shape[:2]
                scale = min(1., 512/max(h,w))
                frame = cv2.resize(frame, (max(2, int(w*scale)//2*2), max(2, int(h*scale)//2*2)))
                if i % 3 == 0 or box is None:
                    boxes = detector.detectMultiScale(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), 1.1, 4, minSize=(40,40))
                    if len(boxes):
                        x,y,bw,bh = max(boxes, key=lambda b: b[2]*b[3]); fh,fw=frame.shape[:2]
                        box = (max(0,x),max(0,y),min(fw,x+bw),min(fh,y+int(bh*1.13)))
                if box is None: continue
                self.frames.append(frame); self.boxes.append(box)
        finally: cap.release()
        if not self.frames: raise ValueError('Visage de face introuvable dans le MP4')
        self.vae = VAE('/opt/weights/vae', use_float16=True)
        self.unet = UNet('/opt/weights/muse/musetalkV15/musetalk.json','/opt/weights/muse/musetalkV15/unet.pth',use_float16=True).model.eval()
        self.pe = PositionalEncoding(384).to('cuda', torch.float16)
        self.encoder = WhisperModel.from_pretrained('/opt/weights/whisper',torch_dtype=torch.float16).to('cuda').eval()
        self.audio = AudioProcessor('/opt/weights/whisper')
        self.history = np.zeros(3200,np.float32)
        yy,xx = np.mgrid[:256,:256]; mask = np.zeros((256,256),np.float32)
        mask[((xx-128)/108)**2 + ((yy-186)/59)**2 < 1] = 1
        self.mask = cv2.GaussianBlur(mask,(21,21),0)[...,None]

    @torch.inference_mode()
    def render(self, samples):
        ids = [int((self.tick+i)*self.source_fps/self.fps)%len(self.frames) for i in range(self.batch)]
        self.tick += self.batch
        window = np.concatenate((self.history,samples.astype(np.float32)/32768.0))
        self.history = window[-3200:]
        if not np.any(samples): return [cv2.cvtColor(self.frames[i],cv2.COLOR_BGR2RGB) for i in ids]
        feat = self.audio.feature_extractor(window,sampling_rate=16000,return_tensors='pt').input_features
        cond = self.audio.get_whisper_chunk([feat],'cuda',torch.float16,self.encoder,len(window),fps=self.fps)[-self.batch:]
        for i in ids:
            if i not in self.latents:
                x,y,r,b=self.boxes[i]; face=cv2.resize(self.frames[i][y:b,x:r],(256,256))
                self.latents[i]=self.vae.get_latents_for_unet(face)
        pred=self.unet(torch.cat([self.latents[i] for i in ids]),torch.zeros(1,device='cuda',dtype=torch.long),encoder_hidden_states=self.pe(cond)).sample
        faces=self.vae.decode_latents(pred); out=[]
        for i,face in zip(ids,faces):
            frame=self.frames[i].copy(); x,y,r,b=self.boxes[i]
            orig=cv2.resize(frame[y:b,x:r],(256,256)); blend=face*self.mask+orig*(1-self.mask)
            frame[y:b,x:r]=cv2.resize(blend.astype(np.uint8),(r-x,b-y))
            out.append(cv2.cvtColor(frame,cv2.COLOR_BGR2RGB))
        return out

    def close(self): self.latents.clear()