"""PC : tunnel HTTPS vers 127.0.0.1:8011. RunPod : un job asynchrone pour toute la durée de la salle."""
import asyncio, os, time, secrets, re, multiprocessing as mp
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Header, Depends

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
tasks={}


def configured():
    import torch
    return bool(os.getenv('GROQ_API_KEY','').strip() and os.getenv('ELEVENLABS_API_KEY','').strip() and torch.cuda.is_available())


def auth(authorization: str=Header(default='')):
    key=os.getenv('NEXA_GPU_TOKEN','').strip()
    if len(key)<32 or not secrets.compare_digest(authorization,'Bearer '+key): raise HTTPException(403)


def validate(job):
    if not configured(): raise ValueError('Clés vocales ou GPU absents')
    now=int(time.time()*1000)
    if not (now<job['ready_by']<=now+180000 and job['ready_by']<=job['absolute_end']<=now+2050000): raise ValueError('Délai expiré')
    if not re.fullmatch(r'[a-f0-9]{24}',job['id']) or not re.fullmatch(r'[a-f0-9]{64}',job['proof']): raise ValueError('Identité incorrecte')
    cb=urlsplit(job['callback']); media=urlsplit(job['media']['url']); room=urlsplit(job['url'])
    if cb.scheme!='https' or cb.path!='/functions/nexaLiveRoom' or not ((cb.hostname or '').endswith('.base44.app') or cb.hostname=='mytok-webapp-ai.com'): raise ValueError('Retour non reconnu')
    if job['media']['kind'] not in ('video','photo') or media.scheme!='https' or not (media.hostname or '').endswith(('.base44.com','.base44.app','.base44.io','.supabase.co','.amazonaws.com','.googleapis.com')): raise ValueError('Média non reconnu')
    if room.scheme!='wss' or not room.hostname: raise ValueError('LiveKit attend WSS')


def child(job):
    from worker import run
    asyncio.run(run(job))


async def supervise(job):
    proc=mp.get_context('spawn').Process(target=child,args=(job,))
    proc.start()
    try:
        while proc.is_alive() and time.time()*1000<job['absolute_end']:
            await asyncio.sleep(.3)
        return {'ended':True}
    finally:
        if proc.is_alive(): proc.terminate()
        await asyncio.to_thread(proc.join,3)
        if proc.is_alive(): proc.kill(); proc.join()
        proc.close()


@app.get('/health',dependencies=[Depends(auth)])
def health(): return {'protocol':'nexa-livekit-v1','ready':configured(),'busy':bool(tasks)}


@app.post('/sessions',status_code=202,dependencies=[Depends(auth)])
async def start(job:dict):
    if tasks: raise HTTPException(409)
    try: validate(job)
    except (ValueError,KeyError,TypeError): raise HTTPException(400)
    task=asyncio.create_task(supervise(job)); tasks[job['id']]=task
    task.add_done_callback(lambda _:tasks.pop(job['id'],None))
    return {'accepted':True}


@app.delete('/sessions/{sid}',dependencies=[Depends(auth)])
async def close(sid:str):
    task=tasks.get(sid)
    if task: task.cancel(); await asyncio.gather(task,return_exceptions=True)
    return {'ok':True}


async def handler(event):
    job=event['input']; validate(job)
    return await supervise(job)


if __name__=='__main__':
    if os.getenv('NEXA_RUN_MODE','pc')=='runpod':
        import runpod
        runpod.serverless.start({'handler':handler})
    else:
        import uvicorn
        uvicorn.run(app,host='0.0.0.0',port=8011,access_log=False)