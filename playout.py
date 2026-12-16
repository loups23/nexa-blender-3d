"""Audio et vidéo issus du même bloc de PCM, cadencés ensemble. Files bornées; interruption sans rejouer l'ancienne voix."""
import asyncio
from collections import deque
import numpy as np
from livekit import rtc
from livekit.agents.voice import io


class AvatarOutput(io.AudioOutput):
    def __init__(self, source):
        super().__init__(label='nexa.gpu',capabilities=io.AudioOutputCapabilities(pause=False),sample_rate=16000)
        self.source, self.parts, self.generation = source, deque(), 0
        self.spoken=asyncio.Event()

    async def capture_frame(self, frame):
        gen=self.generation
        while sum(len(s['data']) for s in self.parts)>32000:
            await asyncio.sleep(.015)
            if gen != self.generation: return
        await super().capture_frame(frame)
        if not self.parts or self.parts[-1]['sealed']:
            self.parts.append(dict(data=bytearray(),sealed=False,played=0,finished=False))
        self.parts[-1]['data'].extend(bytes(frame.data))

    def flush(self):
        super().flush()
        if self.parts: self.parts[-1]['sealed']=True

    def clear_buffer(self):
        super().flush(); self.generation+=1; self.source.clear_queue()
        while self.parts:
            s=self.parts.popleft()
            if not s['finished']: self.on_playback_finished(playback_position=s['played'],interrupted=True)

    def block(self):
        if not self.parts: return bytes(6400),None,0,False
        s=self.parts[0]
        if s.get('in_flight') or (len(s['data'])<6400 and not s['sealed']): return bytes(6400),None,0,False
        data=bytes(s['data'][:6400]); del s['data'][:len(data)]
        last=s['sealed'] and not s['data']
        if last: s['in_flight']=True
        return data.ljust(6400,b'\x00'),s,len(data),last

    async def pump(self, engine, video, first_frame):
        q=asyncio.Queue(1); next_block=asyncio.Event(); next_block.set()
        async def produce():
            while True:
                await next_block.wait(); next_block.clear()
                gen=self.generation; pcm,s,n,last=self.block()
                frames=await asyncio.to_thread(engine.render,np.frombuffer(pcm,dtype='<i2'))
                await q.put((gen,pcm,s,n,last,frames))
        async def play():
            loop=asyncio.get_running_loop(); tick=loop.time()
            while True:
                gen,pcm,s,n,last,frames=await q.get()
                for i,im in enumerate(frames):
                    if gen!=self.generation: break
                    await asyncio.sleep(max(0,tick-loop.time())); tick=max(tick+1/engine.fps,loop.time())
                    if gen!=self.generation: break
                    h,w=im.shape[:2]; video.capture_frame(rtc.VideoFrame(w,h,rtc.VideoBufferType.RGB24,np.ascontiguousarray(im).tobytes()))
                    a=(i*20//len(frames))*160; b=((i+1)*20//len(frames))*160
                    await self.source.capture_frame(rtc.AudioFrame(pcm[2*a:2*b],16000,1,b-a)); first_frame.set()
                    if i==len(frames)//2: next_block.set()
                    if s:
                        s['played']+=max(0,min(b,n//2)-a)/16000
                        if any(pcm[2*a:2*b]): self.spoken.set()
                if gen!=self.generation: next_block.set()
                if last and gen==self.generation:
                    await self.source.wait_for_playout()
                    if gen==self.generation and self.parts and self.parts[0] is s:
                        self.parts.popleft(); s['finished']=True
                        self.on_playback_finished(playback_position=s['played'],interrupted=False)
        jobs=[asyncio.create_task(produce()),asyncio.create_task(play())]
        try: await asyncio.gather(*jobs)
        finally:
            for job in jobs: job.cancel()
            await asyncio.gather(*jobs,return_exceptions=True)