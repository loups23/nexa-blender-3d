"""Processus privé d'un appel NEXA, utilisé sans modification sur PC et RunPod."""
import asyncio, json, os, tempfile, time
from contextlib import suppress
from pathlib import Path
import aiohttp
from livekit import rtc
from livekit.agents import AgentSession, RoomInputOptions, RoomOutputOptions
from livekit.plugins import elevenlabs, groq, silero
from playout import AvatarOutput
from controls import Nexa
from guard import Guard, check_self


async def callback(http,job,event,reason=''):
    async with http.post(job['callback'],json={'action':'worker_'+event,'id':job['id'],'reason':reason},
                         headers={'X-Nexa-Proof':job['proof']},allow_redirects=False,
                         timeout=aiohttp.ClientTimeout(total=8)) as r:
        if r.status!=200: raise RuntimeError('Session expirée ou refusée')
        return await r.json()


async def source(http, media, folder):
    path=Path(folder)/('loop.mp4' if media['kind']=='video' else 'face.jpg')
    limit=(32 if media['kind']=='video' else 8)*1048576
    async with http.get(media['url'],timeout=aiohttp.ClientTimeout(total=40),allow_redirects=False) as r:
        if r.status!=200: raise ValueError('Média inaccessible')
        with path.open('wb') as f:
            async for chunk in r.content.iter_chunked(65536):
                if f.tell()+len(chunk)>limit: raise ValueError('Média trop volumineux')
                f.write(chunk)
    with path.open('rb') as f: sig=f.read(12)
    if media['kind']=='video':
        if sig[4:8]!=b'ftyp': raise ValueError('Format MP4 attendu')
    elif not sig.startswith((b'\xff\xd8\xff',b'\x89PNG')): raise ValueError('Portrait JPG ou PNG attendu')
    return str(path)


def renderer(kind,path):
    import torch
    if not torch.cuda.is_available(): raise RuntimeError('GPU NVIDIA indisponible')
    if kind=='video':
        from video import VideoRenderer
        return VideoRenderer(path)
    from photo import PhotoRenderer
    return PhotoRenderer(path)


async def run(job):
    stop=asyncio.Event(); first=asyncio.Event(); room=rtc.Room(); stage='source'
    pump=engine=voice=audio=video=None
    room.on('participant_disconnected',lambda p:stop.set() if p.identity=='caller' else None)
    room.on('disconnected',lambda *_:stop.set())
    async with aiohttp.ClientSession() as http:
        tmp=tempfile.TemporaryDirectory(prefix='nexa-')
        try:
            path=await source(http,job['media'],tmp.name); stage='model'
            engine=await asyncio.to_thread(renderer,job['media']['kind'],path)
            stage='room'
            if int(time.time()*1000)>=job['ready_by']: raise TimeoutError('Démarrage expiré')
            await room.connect(job['url'],job['token'])
            if 'caller' not in room.remote_participants: raise RuntimeError('Appelant parti')
            participant=room.local_participant
            audio=rtc.AudioSource(16000,1,queue_size_ms=80)
            # Dimensions données par le premier vrai rendu, pas par une image témoin.
            import numpy as np
            stage='model'
            frame=(await asyncio.to_thread(engine.render,np.zeros(3200,dtype=np.int16)))[0]
            h,w=frame.shape[:2]; video=rtc.VideoSource(w,h)
            stage='room'
            await participant.publish_track(rtc.LocalVideoTrack.create_video_track('nexa-face',video),rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_CAMERA,simulcast=False))
            await participant.publish_track(rtc.LocalAudioTrack.create_audio_track('nexa-voice',audio),rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE))
            output=AvatarOutput(audio); pump=asyncio.create_task(output.pump(engine,video,first))
            pump.add_done_callback(lambda _:stop.set())
            stage='voice'
            # L'AgentSession officiel gère les tours, le streaming du LLM, les interruptions et le WebSocket Flash.
            voice=AgentSession(vad=silero.VAD.load(min_silence_duration=.20,max_buffered_speech=30),
                stt=groq.STT(model='whisper-large-v3-turbo',detect_language=True),
                llm=groq.LLM(model='openai/gpt-oss-20b',max_completion_tokens=384),
                tts=elevenlabs.TTS(api_key=os.environ['ELEVENLABS_API_KEY'],http_session=http,
                    model='eleven_flash_v2_5',voice_id=os.getenv('ELEVENLABS_VOICE_ID') or 'Xb7hH8MSUJpSbSDYk0k2',
                    auto_mode=False,chunk_length_schedule=[50,70,100,120]),
                min_endpointing_delay=.18,max_endpointing_delay=.9,preemptive_generation=True)
            voice.output.audio=output
            voice.on('close',lambda *_:stop.set())
            voice.input.set_audio_enabled(False)
            agent=Nexa(room)
            async def protect(action,reason,text,excerpt):
                with suppress(Exception): voice.interrupt()
                with suppress(Exception): await voice.say(text,allow_interruptions=False)
                with suppress(Exception): await participant.publish_data(json.dumps({'action':action,'reason':reason}),topic='nexa.guard',reliable=True,destination_identities=['caller'])
                with suppress(Exception): await callback(http,job,'guard',json.dumps({'action':action,'reason':reason,'excerpt':excerpt[:300]}))
                if action=='cut': stop.set()
            # Vision IA : ce que voit la caméra. Garde-fou image toujours actif (avertir, puis couper), petites blagues sur un détail.
            seen={'warned':0.0,'cutting':False,'reacted':time.time()}
            async def on_vision(v):
                await agent.see(v.get('description',''))
                now=time.time()
                if v.get('safety','ok')!='ok':
                    reason=str(v.get('safety_reason') or 'une tenue ou un geste inapproprié')[:200]
                    if not seen['warned'] or now-seen['warned']>90:
                        seen['warned']=now
                        await protect('warn','tenue_indecente',f'Attention, je vois {reason}. Merci de te couvrir ou de changer de cadrage tout de suite, sinon je coupe l’appel.',reason)
                    elif now-seen['warned']>6 and not seen['cutting']:
                        seen['cutting']=True
                        await protect('cut','tenue_indecente','Je t’avais prévenu : je coupe l’appel maintenant et je le signale à MyTok.',reason)
                    return
                seen['warned']=0.0
                react=str(v.get('react') or '')[:200]
                if react and now-seen['reacted']>45:
                    seen['reacted']=now
                    with suppress(Exception): voice.generate_reply(instructions=f'Tu remarques maintenant : {react}. Réagis spontanément en une phrase (petite blague gentille si c’est drôle), puis reprends la conversation.')
            def on_data(packet):
                if not packet.participant or packet.participant.identity!='caller': return
                if packet.topic=='nexa.vision':
                    with suppress(Exception): asyncio.create_task(on_vision(json.loads(packet.data.decode())))
                elif packet.topic=='nexa.game':
                    # Jeu de cartes : c'est au tour de NEXA (ou partie finie), elle commente et joue.
                    with suppress(Exception): voice.generate_reply(instructions=str(json.loads(packet.data.decode()).get('text',''))[:1500])
            room.on('data_received',on_data)
            # Garde-fou de la voix (activé par l'administrateur) : insultes, pièges de répétition, voix qui boucle.
            if job.get('guard'):
                guard=Guard()
                def on_heard(ev):
                    if not ev.is_final: return
                    action,reason,text=guard.on_user(ev.transcript)
                    if action: asyncio.create_task(protect(action,reason,text,ev.transcript))
                def on_item(ev):
                    item=ev.item
                    if getattr(item,'role','')=='assistant' and check_self(item.text_content or ''):
                        asyncio.create_task(protect('cut','boucle_voix',Guard.LOOP,item.text_content or ''))
                voice.on('user_input_transcribed',on_heard)
                voice.on('conversation_item_added',on_item)
            await voice.start(agent=agent,room=room,
                room_input_options=RoomInputOptions(participant_identity='caller',text_enabled=False,pre_connect_audio=False),
                room_output_options=RoomOutputOptions(audio_enabled=False,transcription_enabled=False))
            await asyncio.wait_for(first.wait(),18)
            stage='room'
            # Ne facturer ni la mise en route du GPU ni une salle vide ou un lecteur bloqué.
            answer=await participant.perform_rpc(destination_identity='caller',method='nexa.media',payload='{}',response_timeout=25)
            if answer!='playing' or stop.is_set(): raise RuntimeError('Lecture non confirmée')
            stage='voice'
            voice.say('Bonjour, je suis NEXA 2.2, ton assistante IA. Je t’écoute.')
            await asyncio.wait_for(output.spoken.wait(),18)
            if stop.is_set(): raise RuntimeError('Synthèse interrompue')
            stage='quota'; clock=await callback(http,job,'ready')
            deadline=asyncio.get_running_loop().time()+max(0,(clock['endsAt']-clock['now'])/1000)
            await participant.publish_data(json.dumps(clock),topic='nexa.clock',reliable=True,destination_identities=['caller'])
            voice.input.set_audio_enabled(True)
            stage='voice'
            while not stop.is_set():
                left=deadline-asyncio.get_running_loop().time()
                if left<=0: break
                try: await asyncio.wait_for(stop.wait(),min(18,left))
                except asyncio.TimeoutError:
                    left=deadline-asyncio.get_running_loop().time()
                    if left>0:
                        clock=await asyncio.wait_for(callback(http,job,'pulse'),min(8,left))
                        deadline=min(deadline,asyncio.get_running_loop().time()+(clock['endsAt']-clock['now'])/1000)
            if pump.done() and not pump.cancelled() and pump.exception(): stage='model'; raise RuntimeError('Rendu arrêté')
            stage='ended'
        except Exception as exc:
            print('NEXA interruption',stage,type(exc).__name__,flush=True)
        finally:
            stop.set()
            if pump: pump.cancel()
            if audio: audio.clear_queue()
            # Couper les pistes avant les opérations de nettoyage réseau.
            notify=asyncio.create_task(callback(http,job,'end',stage))
            with suppress(Exception): await asyncio.wait_for(room.disconnect(),4)
            with suppress(Exception): await notify
            if voice:
                with suppress(Exception): await asyncio.wait_for(voice.aclose(),4)
            if pump: await asyncio.gather(pump,return_exceptions=True)
            if audio: await audio.aclose()
            if video: await video.aclose()
            if engine: engine.close()
            tmp.cleanup()