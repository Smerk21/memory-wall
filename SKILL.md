---
name: memory-wall
description: Edits a square 1:1 "3D memory wall" recap reel from one hero video (a person filmed from behind, sitting in a room) plus 10-20 different clips, timed to a trend sound (built in) or the user's own song. The clips float in 3D around and behind the person, the opening is black and white with a white silhouette flash, and big text changes on the beat, such as "Thank you 2026" to "Hello 2027". Use whenever the user wants a year recap, memory wall, floating clips, photo dump, birthday, trip, wedding, farewell or "goodbye 2026 / hello 2027" reel, or uploads a hero video together with a bunch of clips and asks for an edit, even if they don't name the style. Square only, Mac only. Not for talking-head edits, subtitles or vertical 9:16 videos.
---

# Memory wall reel (square 1:1)

One command does the heavy work: `scripts/wall` in this skill's folder. It picks good moments, cuts the person out, times everything to the song and renders. Your part is judgement: look at the pictures it makes, correct what it guessed wrong, and show the user the result.

The result is always 1080x1080, about 13.4 seconds, 24 fps. If someone asks for vertical, say this skill makes square videos only. Don't crop or pad the result into another shape, because the clips are arranged for the square.

The person is usually a creator, not a coder. Talk in short plain sentences and never show them commands or settings.

## 1. Get the files

Needed: the hero video, 10-20 clips (photos work too), and the words. A song is optional. Use what they already gave. Ask once, in one message, only for what is missing:

- **No song given:** don't ask for one. Leave out `--music`: the reel is then timed to the trend sound this look comes from, whose beat times are built in. The audio itself is not included because it belongs to its creator, so the video is silent unless this Mac has a private copy (the command says which). If it is silent, tell the user how to finish: open [this audio](https://www.instagram.com/reels/audio/1338847798295413/) on their phone, tap "Use audio", add the video, and start the sound from the very beginning so the beats line up.
- **Their own song:** pass it with `--music` and every cut follows its sounds. A video file with the song in it is fine too.
- **No words given:** use "Thank you 2026" and "Hello 2027" with the years that fit today's date, and tell them.
- **Haven't filmed the hero yet:** give them this. Phone on a tripod, wide shot, don't move it. Film the empty room for 5 seconds. Walk in, sit down with your back to the camera, stay still for 6 seconds. Raise both arms in a big stretch, hold for 2-3 seconds, open them wide and let them drop, then stay still for 5 seconds. A lamp or a screen in the background looks great. All in one recording.

The empty room can also be a separate video from the same spot (`--empty`). Without one, the reel simply opens with the person already there.

## 2. Start the project

Use a new folder in the user's working folder. Clips can be files, folders or both.

```bash
scripts/wall new <job folder> --hero <video> --clips <files or folder> [--music <song>] --top1 "Thank you" --big1 2026 --top2 "Hello" --big2 2027
```

The first run prepares its own tools and can take a few minutes. After that this step takes about half a minute.

Look at the three pictures in `<job>/look/`:

- `hero.jpg`: the hero with times. Check the printed guesses: **seated** (sitting still, back to the camera), **arms_open** (raised arms just start to come down and open; this moment lands on the text change) and **empty** (nobody in the room). For an exact time use `scripts/wall look <job> hero 19 22`.
- `shots.jpg`: the chosen moments. The bright part is what will be shown, the dark part is cut off.
- `clips.jpg`: all clips over time, to find better moments.

## 3. Correct `project.json`

- `hero.seated`, `hero.arms_open`, `hero.empty.t`: seconds in the hero. If there is no stretch, set `arms_open` to null.
- `shots`: replace weak ones: feet, bare ground, blur, a face cut in half, two nearly identical moments. `t` is the start in seconds, `box` is `[left, top, right, bottom]` as shares of the picture. Keep faces whole with a little air above. Around 35 shots fills every place once.
- `text`: `big1` and `big2` work best at 4-6 letters, because long words shrink to fit. The change types over whatever both share ("202" stays, "6" becomes "7").
- `timing`: found from the song. `color` is when the black and white ends, `thanks` when the small text and the flash appear, `switch` when the text changes, `end` the length. Everything else moves with these. If the song's best part comes later, run `scripts/wall timing <job> <start second>`.

## 4. Build and preview

```bash
scripts/wall prep <job>
scripts/wall still <job>
```

`prep` only redoes what changed, so run it after every edit of `project.json`. Then look at:

- `look/cutout.jpg`: the red area should be the person and their chair. If furniture or a guitar is red too, add its area to `hero.exclude` as `[left, top, right, bottom]` shares.
- `look/preview.jpg`: ten moments of the reel. Check that the head and any raised hands are inside the picture, the text is readable, no face is sliced at the edge, and the same clip isn't next to itself.

Fixes:

| Problem | Change |
|---|---|
| Person too big or hands cut off | lower `hero.zoom` (1.0 is normal, 0.9 is wider) |
| Room too dark or too bright | `hero.brightness` (1.2 brighter, 0.8 darker) |
| One clip looks bad in its place | `scripts/wall plan <job>` lists the places; set `"pins": {"12": "c03a"}` |
| Different font | `font`: path to a font file |

Read the WARNING lines too. They say what is wrong and usually how to fix it.

## 5. Render and check

```bash
scripts/wall render <job>
```

It prints its own checks (size, length, black frames, loudness) and makes `look/final.jpg`. Look at that picture before you send anything. If a line says PROBLEM, fix it first.

Send the user the video with one or two sentences on what they'll see, plus anything they should know: a song that may be muted on Instagram because it isn't theirs, a hero that was too dark or too close, clips that repeat because there were few. Then ask what to change. For small changes, edit `project.json`, run `prep`, preview the affected times with `still <job> 3.5,7.2`, and render again.

## Good to know

- Never change the user's original files. Everything is made inside the job folder. `work/` is only needed for more changes; ask before deleting it.
- The look (colours, positions, flashes) lives in `scripts/comp.py`. The user approved it, so leave it alone unless they ask for a different look.
- iPhone HDR clips are converted automatically. If skin still looks red or washed out, check that the clip is listed as `hlg` or `pq` when the project starts.
- This skill works in any agent that reads `SKILL.md` skills, such as Claude Code, Cursor and Codex. `scripts/wall` means the file inside this skill's own folder, so call it by its full path. It writes to the job folder and `~/.cache/memory-wall`, uses the Mac's video chip, and needs internet on the first run only. If the app's sandbox blocks any of that, ask the user to approve running the command outside the sandbox.
