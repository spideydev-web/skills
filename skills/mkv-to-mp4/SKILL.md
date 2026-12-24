---
name: mkv-to-mp4
description: Use when converting MKV or other video files to MP4 for playback on a TV, smart TV, USB stick, car stereo, console or set-top box - especially when the player says "unsupported file", "file format not supported", shows folders but no files, or plays some files but not others. Covers remuxing without re-encoding, stripping tracks the player rejects, FAT32 limits and repairing a stick the player stopped reading.
license: MIT
compatibility: "Works in Claude Code, Codex, Antigravity. Needs: ffmpeg, ffprobe."
---

# MKV to MP4 for dumb players

Talk to the user in their language.

<!-- doctor:start -->
## Before you start

Read `requirements.json` in this skill's folder and check it at every start, or when the user asks for a check.

1. If your environment or operating system is not listed, say the skill can't run here and where it can, link https://github.com/spideydev-web/skills#requirements, and stop.
2. Run each `check` command and see that each key's variable is set. Use no network and never test or print a key. If nothing is missing, go on without mentioning the check.
3. Otherwise show a "You need" list with ✓ and ✗, in the user's language and in plain words. Offer to install each missing item from its `guide`, and install it only after a yes; if you can't, give the steps one at a time. A missing required item stops the skill until it is installed: show the list and don't replace the item with a workaround of your own. A missing `optional` item doesn't stop the skill: say what won't work and go on.
4. Keys are never pasted in chat: say which file they go in.
<!-- doctor:end -->

## Overview

Hardware players (TVs, car stereos, set-top boxes) are far pickier than computers. A file that plays perfectly in VLC gets rejected as "unsupported" because of a single track the player's decoder does not understand.

**Core principle: don't guess what the player supports — probe a file that already works on it and match that profile.** The working files on the device are the spec.

Almost every conversion is a *remux*, not a re-encode: the video and audio streams are copied byte-for-byte into a new container. It takes seconds per GB instead of hours, and loses zero quality. Re-encode only when a codec is genuinely unsupported.

## When to Use

- "Unsupported file" / "file format not supported" on a TV or media player
- MKV that must become MP4 for a device that only reads MP4
- Some files on a USB stick play, others do not
- The player shows the folder structure but no files inside
- Preparing a batch of films for a USB stick

Not for: re-encoding to save space, changing resolution, editing video. Those are different jobs.

## The Workflow

### 1. Probe the source

```bash
ffprobe -v error -show_entries stream=index,codec_type,codec_name,profile,width,height,level -of csv=p=0 input.mkv
```

### 2. Probe a file the player ALREADY plays

This is the step people skip, and it is the one that solves the problem.

```bash
for f in /Volumes/STICK/**/*.mp4; do
  printf "%-45s " "$(basename "$f")"
  ffprobe -v error -show_entries stream=codec_type,codec_name,profile,width,height,level -of csv=p=0 "$f" | tr '\n' ' '
  echo
done
```

Diff the two lists. The extra stream or the outlier value in the broken file is your culprit. Common finding: every working file has exactly **video + audio and nothing else**.

### 3. Remux to match

```bash
ffmpeg -i input.mkv \
  -map 0:v:0 -map 0:a:0 \
  -c copy -sn -dn \
  -movflags +faststart \
  output.mp4
```

| Flag | Why |
|------|-----|
| `-map 0:v:0 -map 0:a:0` | first video + first audio only, explicitly |
| `-c copy` | no re-encoding — seconds, not hours, zero quality loss |
| `-sn` | drop subtitles — the single most common cause of "unsupported" |
| `-dn` | drop data streams (timecode, chapters metadata) |
| `+faststart` | moves the index to the front; some players need it, all benefit |

To pick a specific audio track (e.g. Italian instead of English), list them with `ffprobe` and use `-map 0:a:2`.

### 4. Verify before ejecting

```bash
ffprobe -v error -show_entries stream=index,codec_type,codec_name -show_entries format=duration -of default=nw=1 output.mp4
```

Duration must match the source. Stream list must match the working-file profile. A missing `moov atom` here means the file is truncated or `+faststart` is still running — wait for the prompt to return and re-check.

## Quick Reference

| Symptom | Cause | Fix |
|---------|-------|-----|
| "Unsupported file", others play | subtitle / data track | `-sn -dn` |
| Nothing plays, folders visible | corrupt FAT directory | macOS: `sudo fsck_msdos -y /dev/rdiskNs1` |
| File > 4 GB won't copy | FAT32 limit | exFAT, or re-encode smaller |
| Plays but no sound | audio codec (DTS, TrueHD, E-AC3) | `-c:v copy -c:a aac -b:a 192k` |
| Stutters, video too advanced | H.265/HEVC or level too high | re-encode: `-c:v libx264 -crf 20 -preset fast` |
| `moov atom not found` | probed mid-write, or truncated | wait for completion, re-probe |
| Player ignores the file entirely | odd characters in filename | rename to `Film-Title.mp4` style |

## Filenames

Dumb players choke on characters their filesystem layer half-supports. Match the naming of files that already work — usually ASCII, no spaces:

```bash
Walter-Mitty.mp4          # safe
Amélie (2001).mp4          # spaces + parentheses + accents: risky
```

## Batch a Folder

```bash
for f in *.mkv; do
  out="${f%.mkv}.mp4"
  [ -e "$out" ] && { echo "SKIP $f (the MP4 is already there)"; continue; }
  if ffmpeg -nostdin -n -v error -i "$f" -map 0:v:0 -map 0:a:0 -c copy -sn -dn \
    -movflags +faststart "$out"
  then echo "OK  $f"
  else rm -f "$out"; echo "FAIL $f"   # only what this run created: it was not there before
  fi
done
```

`-nostdin -n` keeps the loop from stopping on a question and never overwrites an
MP4. The `SKIP` line is there because some ffmpeg versions report success when
they refuse to overwrite, which would print `OK` for a file that wasn't converted.

Convert to local disk first, then copy to the stick. Reading and writing 1.6 GB on the *same* USB stick halves the bandwidth and turns a 1-minute job into 10.

## When the Player Stops Reading the Stick Entirely (macOS)

The repair commands below are for macOS only.

Folders visible, contents empty — after writing to it from a Mac:

```bash
diskutil unmount /Volumes/STICK
sudo fsck_msdos -n /dev/rdisk<N>s1     # -n = read-only, diagnose first
sudo fsck_msdos -y /dev/rdisk<N>s1     # repair only after reading the report
diskutil mount /dev/disk<N>s1
```

Get `<N>` from `diskutil info /Volumes/STICK`. Warnings about `.`/`..` entries with a wrong start cluster are enough to abort a TV's directory scan even though macOS reads the stick fine.

Then strip the macOS metadata that clutters some players' indexes:

```bash
dot_clean -m /Volumes/STICK
sudo rm -rf /Volumes/STICK/.Spotlight-V100 /Volumes/STICK/.fseventsd /Volumes/STICK/.Trashes
diskutil eject /Volumes/STICK
```

Always `diskutil eject` — never just pull the stick. macOS buffers FAT directory writes, and a dirty unmount leaves the player reading a half-written directory.

## macOS Gotcha: ~/Downloads Is Unreadable

On macOS, TCC blocks non-Apple binaries from reading `~/Downloads`, `~/Desktop` and `~/Documents`. `ls` shows the file, `ffmpeg` and even `head` return **"Operation not permitted"**.

Three ways out:
1. Move the file elsewhere first: `mv ~/Downloads/film.mkv /tmp/`
2. Run the ffmpeg command in Terminal.app (which has its own TCC grant)
3. Grant Full Disk Access to the calling app in System Settings → Privacy & Security

## Common Mistakes

- **Re-encoding when a remux would do.** If the codecs are already supported, `-c copy` is 100x faster and lossless. Only re-encode the stream that is actually rejected.
- **Guessing the player's limits instead of probing a working file.** The answer is already on the device.
- **Changing several things at once.** Strip subtitles first, re-test, then move on. Otherwise you never learn what the player actually rejected.
- **Probing the output while `+faststart` is still rewriting it.** Looks like corruption, isn't.
- **Assuming a failed write formatted the stick.** ffmpeg writes one file; it never touches the filesystem. Check with `ls` and `df -h` before panicking.
