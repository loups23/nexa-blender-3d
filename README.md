# Serveur Blender MyTok (RunPod Serverless)

GPT-6.3 Astra écrit le script Blender, ce serveur construit la scène, la rend en HD (Cycles GPU) et exporte le modèle 3D en `.glb` pour ROBTOK.

## Mise en ligne (une fois)
1. Mets ces 3 fichiers dans un dépôt GitHub (privé conseillé), par exemple `robtok-blender`.
2. RunPod > Serverless > New Endpoint > **GitHub Repo** : choisis ce dépôt (RunPod construit l'image avec le Dockerfile).
3. GPU : 24 Go (RTX 4090 / A5000) suffit. Workers actifs : **0** (tu ne paies que pendant les rendus). Délai d'inactivité : 5 s. Délai max d'exécution : 900 s.
4. Copie l'adresse du point d'accès `https://api.runpod.ai/v2/<ID>` dans le secret **RUNPOD_BLENDER_URL** de MyTok (la clé RUNPOD_API_KEY est déjà enregistrée).

## Coût
Payé à la seconde de GPU : un rendu prend en général 1 à 4 minutes (le premier démarrage est plus long, le temps de charger l'image).

## Réglages
Variable d'environnement facultative `BLENDER_SAMPLES` (96 par défaut) : plus haut = plus beau mais plus long.
