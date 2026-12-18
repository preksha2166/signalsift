# Demo video

How the demo video is made. No screen-recording software and no video editor are needed:

1. `python video/make_cards.py`: renders the title card, end card, architecture slide and scene labels (`cards/`).
2. `python video/record_screen.py`: drives the live app with an automated browser (Playwright + Edge),
   with a visible cursor, and records 1080p frames plus a log of when each step happened (`work/beats.json`).
3. A person reads [VOICE_SCRIPT.md](VOICE_SCRIPT.md) into a voice recorder.
4. `python video/sync.py build VOICE_FILE`: Whisper finds each line in the voice. Each stretch of screen is
   sped up, or held with a slow zoom, so every click lands on its words. Then it adds captions, cards and
   labels, cleans the voice, and keeps the result under 3:00 (`out/signalsift_demo.mp4`).

`python video/sync.py tts` makes a robot placeholder voice (Windows SAPI) for checking the timing.
