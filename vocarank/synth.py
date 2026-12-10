"""Voice-synthesizer artist types: the one definition shared by the API and the jobs."""

# Artist types that count as a synthesized vocalist (Vocaloid, UTAU, Synthesizer V, ...).
SYNTH_TYPES = (
    'Vocaloid', 'UTAU', 'CeVIO', 'SynthesizerV', 'NEUTRINO',
    'AIVOICE', 'VOICEVOX', 'NewType', 'Voiceroid', 'ACEVirtualSinger',
    'VoiSona', 'OtherVoiceSynthesizer'
)

# Stricter set used by the vocaloid-only ranking filter. OtherVoiceSynthesizer is excluded:
# it is a catch-all that includes non-vocaloid tools (e.g. Delay Lama).
# songs.has_synth_vocalist is true when a song has an artist of one of these types.
RANKING_SYNTH_TYPES = tuple(t for t in SYNTH_TYPES if t != 'OtherVoiceSynthesizer')

# The engines the statistics charts show, in their display order (vocarank/vocaloid_stats.py).
STATS_ENGINE_TYPES = ('Vocaloid', 'UTAU', 'SynthesizerV', 'CeVIO', 'VoiSona', 'OtherVoiceSynthesizer', 'NEUTRINO')
