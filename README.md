# memory-wall

An agent skill that edits a square (1:1) "3D memory wall" recap reel. Give it one hero video filmed from behind and 10-20 clips or photos. The clips float around the person, and the text changes on the beat ("Thank you 2026" to "Hello 2027").

## Needs

- A Mac with Apple's command line tools (`xcode-select --install`)
- ffmpeg (`brew install ffmpeg`)
- Internet on the first run, to set up its Python packages

## Install

Claude Code (Cursor also reads this folder):

```bash
git clone https://github.com/Smerk21/memory-wall.git ~/.claude/skills/memory-wall
```

Codex (Cursor also reads this folder):

```bash
git clone https://github.com/Smerk21/memory-wall.git ~/.agents/skills/memory-wall
```

Restart the app, attach the videos and ask for a memory wall reel. Codex and Cursor may ask you to approve commands, because the skill uses the Mac's video chip and a cache folder in your home folder.

## The song

You don't need to add one. The reel is timed to the trend sound by default, and comes out silent: open [this audio](https://www.instagram.com/reels/audio/1338847798295413/) in Instagram, tap "Use audio", add your video and start it from the very beginning. The audio is not in this repo because it belongs to its creator.

Want another song? Attach it, and the cuts follow that one instead.

## Filming the hero video

Phone on a tripod, wide shot, one recording: empty room for 5 seconds, sit down with your back to the camera, stay still for 6 seconds, stretch both arms up for 2-3 seconds, open them wide, then stay still for 5 seconds.

## Font

Includes Archivo Black (SIL Open Font License, see `assets/`). Set `font` in a project's `project.json` to use another one.
