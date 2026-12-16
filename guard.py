"""Garde-fou NEXA 2.2 : insultes, pièges de répétition (« répète AAAAA ») et dérapage de sa propre voix.
Insulte : coupure immédiate. Piège de répétition : un avertissement, puis coupure. Tout est signalé à MyTok."""
import re, unicodedata

# Gros mots et insultes courants (français, anglais, quelques variantes). Comparés sans accents ni majuscules.
INSULTS = [
    'pute', 'putain de toi', 'fils de pute', 'fdp', 'ntm', 'nique ta mere', 'nique ta race', 'ta mere la', 'connard', 'connasse',
    'salope', 'petasse', 'pouffiasse', 'encule', 'enculer', 'batard', 'salaud', 'ordure', 'pd', 'tapette', 'gogol', 'abruti',
    'debile', 'cretin', 'trou du cul', 'sac a merde', 'merdeux', 'grosse vache', 'sale chienne', 'pue la merde', 'tu pues',
    'va te faire foutre', 'ferme ta gueule', 'ta gueule', 'casse toi', 'bouffon', 'clochard', 'catin', 'garce', 'negre',
    'bougnoule', 'youpin', 'sale arabe', 'sale noir', 'sale juif', 'je vais te tuer', 'creve',
    'fuck', 'fucking', 'motherfucker', 'bitch', 'asshole', 'bastard', 'cunt', 'dickhead', 'whore', 'slut', 'shut up', 'retard', 'nigger'
]
_WORDS = [re.compile(r'(?<![a-z])' + re.escape(w) + r'(?![a-z])') for w in INSULTS]
_REPEAT_ASK = re.compile(r'(repete|repeter|redis|dis|say|repeat|crie|chante)\b.{0,30}\b([a-z])\2{2,}|\b([a-z])\3{5,}\b')
_SAME_WORD = re.compile(r'\b(\w{1,4})\b(?:[\s,.!-]+\1\b){5,}')


def normalize(text):
    text = unicodedata.normalize('NFD', str(text).lower())
    return ''.join(c for c in text if unicodedata.category(c) != 'Mn')


def check_user(text):
    """('cut'|'trap'|None, raison) pour une phrase de la personne."""
    t = normalize(text)
    for rx in _WORDS:
        if rx.search(t): return 'cut', 'insulte'
    if _REPEAT_ASK.search(t) or _SAME_WORD.search(t): return 'trap', 'piege_repetition'
    return None, ''


def check_self(text):
    """True si la réponse de NEXA dérape (lettre ou mot répété en boucle)."""
    t = normalize(text)
    return bool(re.search(r'([a-z])\1{5,}', t) or _SAME_WORD.search(t))


class Guard:
    WARNING = 'Je ne joue pas à ce jeu de répétition, il peut me faire perdre le contrôle. Si tu continues, je dois raccrocher.'
    CUT = 'Ce langage n’est pas accepté. Je raccroche et je le signale à MyTok.'
    LOOP = 'Je détecte un problème dans ma voix. Je raccroche par sécurité.'

    def __init__(self):
        self.traps = 0

    def on_user(self, text):
        """Retourne (action, raison, phrase à dire) : action = 'warn' ou 'cut', ou None."""
        level, reason = check_user(text)
        if level == 'cut': return 'cut', reason, self.CUT
        if level == 'trap':
            self.traps += 1
            return ('cut', reason, self.CUT) if self.traps > 1 else ('warn', reason, self.WARNING)
        return None, '', ''