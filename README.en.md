<div align="center">

<a href="https://github.com/Chaba420/clipsel/releases/latest"><img src="bilder/kopf-en.png" alt="Clipsel: The best moment is already over? Clipsel still has it. A racing game at sunset, below it a film strip: older footage is deleted, the last 30 seconds become your clip with Alt + F9."></a>

<h3>A free clipping program for Windows and Linux</h3>

No account, no ads, no uploads. Your clips stay on your PC.

<a href="https://github.com/Chaba420/clipsel/releases/download/v0.15.0/clipsel_0.15.0_all.deb"><img src="bilder/laden-en.png" alt="Download for Linux" width="220"></a>

<a href="https://github.com/Chaba420/clipsel/releases/download/v0.15.0/Clipsel-Setup.exe"><b>⬇ Download for Windows</b></a>

Beta for Windows 10 and 11, and for Debian, Ubuntu and related systems with X11<br>
<a href="#install">How to install it</a> &nbsp;&nbsp; <a href="README.md">Auf Deutsch lesen</a>

</div>

<br>

## Play, press, share

Clipsel runs in the background and only ever keeps the last few seconds. When something happens, press <kbd>Alt&nbsp;+&nbsp;F9</kbd> and the last 30 seconds are saved as a clip. Your game just keeps going. The clip is already on the clipboard, so <kbd>Ctrl&nbsp;+&nbsp;V</kbd> puts it into the chat.

<div align="center">
<img src="bilder/demo.gif" width="600" alt="Animation, in German: Alt + F9 saves a clip in the game. It is played, trimmed to 8.4 seconds and saved as a new clip.">
</div>

## All clips in one place

Watch, rename or star them, or drag them straight into the chat.

<img src="bilder/overview-en.png" alt="The overview “Your clips”: eight cards with thumbnail, length, time, file size and a copy button">

## Just the good part

Set start and end, cut parts out, write text on the picture and show the best moment in slow motion. The original is always kept.

<img src="bilder/edit-en.png" alt="The “Edit” page: a large picture with added text, settings in tabs on the right, tools and the timeline with pictures and waveform below">

## Small enough for Discord

“Copy small” turns a large clip into a version below 20 MB and puts it on the clipboard, so you can send it without Nitro.

<img src="bilder/window-en.png" alt="A racing game drawn for this page, at the bottom right the small window after saving with its buttons, one of them “Copy small”">

## What else is in it

<details>
<summary><b>All features</b></summary>
<br>

**Record and find clips**

- **Pick a length:** 15 or 30 seconds, 1, 2 or 5 minutes. A second key can save a different length.
- **Full screen only:** If you like, Clipsel only buffers while a game or video runs in full screen on the recorded screen. You can chat on a second one meanwhile.
- **Long recordings** start and stop with their own key. While saving, they briefly need twice the space.
- **Everything at a glance:** Each card shows a thumbnail, the length, the time and the file size. Click it to play the clip.
- **Drag clips out:** Drag clips by their thumbnail into a chat, a folder or a video editor, several together if you like. The original stays where it is.
- **Keep things tidy:** Rename clips, star them or move them to the recycle bin. From nine clips on, a bar appears for searching, sorting and showing only starred clips.

**Edit**

- **Trim:** Set start and end and cut boring parts out of the middle. The timeline shows pictures and sound; zoom in with Ctrl + mouse wheel and cut to the exact frame.
- **Text:** Write directly on the picture, with several lines and emoji, and move it with the mouse.
- **Single parts:** After splitting, make each part slower, faster or quieter, or zoom in.
- **Crop:** Square, vertical (9:16) or classic (4:3). Drag the crop to where the action is.
- **Adjust the sound:** Volume from 0 to 150 percent. If the microphone has its own track, you set your voice and the computer sound separately.
- **And more:** Fade in and out, save a frame as PNG, join several clips.
- **Watermark:** If you like, your finished videos show a small “made with Clipsel” at the bottom left. It is off by default.

The original is always kept.

**Convert**

Drag video and audio files into the window, several at once if you like, and choose one of twelve formats: MP4, MKV, WebM, MOV, AVI, GIF, MP3, M4A, Opus, OGG, FLAC or WAV. They do not have to come from Clipsel. Except for FLAC and WAV, you choose between “Low”, “Medium” and “Best”. HDR videos are adapted to normal screens (SDR). The results are saved next to the original, and existing files are never overwritten.

**Settings**

- **Picture:** The main screen, another screen, the active window or your own area, at 30, 60 or 120 frames per second, scaled down to 1080p or 720p if you like.
- **Sound:** Computer sound is on from the start, and you can add the microphone. A level bar shows whether it works. If both are on, each is also stored as its own track in the clip.
- **Notices:** The small window, a sound signal and the marker on the screen can each be turned on or off.
- **Program:** English or German. It can start at login, without a window.

Clipsel tells you when disk space runs low. It never deletes clips on its own.

</details>

<details>
<summary><b>More about the size for Discord</b></summary>
<br>

“Copy small” then appears in the small window after saving, and it is always in the clip’s menu. Once Clipsel says it is copied, paste it with Ctrl + V. It stays below 20 MB, which Discord currently accepts without Nitro ([details from Discord](https://support.discord.com/hc/en-us/articles/25444343291031-File-Attachments-FAQ), as of December 2026). If the limit is lower elsewhere, set 10 MB in the settings.

You can also set a size when you edit or convert to MP4, MKV, WebM or MOV. Clipsel tells you beforehand if the picture will suffer.

</details>

<details>
<summary><b>All keys</b></summary>
<br>

| Key | What it does |
|---|---|
| **Alt + F9** | Saves the last seconds as a clip. |
| **Alt + Shift + F9** | Starts a long recording and stops it again. |
| not set at first | “Second clip”: saves a different length, for example the last 2 minutes. |
| not set at first | “Save picture”: puts the current picture into the clip folder as PNG. |

The keys work everywhere, even when another program is in front. You can change them in the settings, the two unassigned ones under “More”. Function keys, Print Screen, Pause and Scroll Lock work on their own, all others need Ctrl, Alt or the Windows key as well (on Linux it is called Super). F12 does not work on Windows, which keeps it for itself. You also can’t choose keys like Ctrl + C, because other programs need them.

Some desktops already use Alt + F9, and so does the NVIDIA overlay on Windows. If your clip key is taken, “Choose another key” appears above the clips. Click it and press the new one.

</details>

## Install

Clipsel is a **beta**: it works, but has not been tried on many computers yet.

### Windows

You need 64-bit Windows 10 or 11 and Microsoft’s “WebView2 Runtime”. It normally comes with Windows. If it is missing, Clipsel tells you when it starts.

1. Download [Clipsel-Setup.exe](https://github.com/Chaba420/clipsel/releases/download/v0.15.0/Clipsel-Setup.exe) and run it. It does not need administrator rights.
2. Windows shows “Windows protected your PC”, because Clipsel is not code-signed and Windows does not know the publisher. If you downloaded the file from here and trust it, click “More info”, then “Run anyway”.
3. Start Clipsel from the Start menu.

To check the file, compare `Get-FileHash Clipsel-Setup.exe` in PowerShell with `SHA256SUMS.txt` on the [download page](https://github.com/Chaba420/clipsel/releases/latest). If Smart App Control blocks it, Clipsel won’t run on that PC. Please don’t turn the protection off for it.

To use it without installing, get `Clipsel-Windows.zip` from the download page, unpack all of it and double-click “Clipsel starten.cmd”. Windows may warn you about that, too.

### Linux

You need Linux with an **X11** session. Wayland is not supported yet. `echo $XDG_SESSION_TYPE` in a terminal must print `x11`. Ubuntu 25.10 and later no longer offer an X11 session with GNOME, so Clipsel does not run there.

1. Download [clipsel_0.15.0_all.deb](https://github.com/Chaba420/clipsel/releases/download/v0.15.0/clipsel_0.15.0_all.deb). All versions are on the [download page](https://github.com/Chaba420/clipsel/releases/latest).
2. Open a terminal in the folder with the file and run:

   ```sh
   sudo apt install ./clipsel_0.15.0_all.deb
   ```

3. Start Clipsel from the application menu.

`apt` installs FFmpeg and the other programs it needs. The package is meant for Debian, Ubuntu and related systems.

<details>
<summary><b>What has and has not been tested</b></summary>
<br>

| What | Status |
|---|---|
| Linux with X11 and an NVIDIA card | Tried on a desktop. |
| In a real game | Minecraft at 2560 × 1440 and 30 frames per second: smooth. No other games yet. |
| Windows 11 with an NVIDIA card | Tried on one PC with two screens. |
| Windows 10, HDR screens | Not tried yet. |
| Linux with two screens, Cinnamon | Not tried yet. |
| AMD or Intel graphics | Never tried. On Linux the processor does the encoding then, which costs more performance. |
| Linux with Wayland | Not supported. |
| The `.deb` package | New. Earlier versions are installed on a few computers, 0.15.0 has only been tested automatically so far. |

Are you using Clipsel on a different computer? Then [a short note](https://github.com/Chaba420/clipsel/issues) helps a lot, even if everything works.

</details>

<details>
<summary><b>Run from source</b></summary>
<br>

Instead of the package you can run Clipsel from source. On Debian 13 and Ubuntu 26.04, install this first:

```sh
sudo apt install git python3-gi python3-gi-cairo gir1.2-gtk-3.0 gir1.2-webkit2-4.1 python3-xlib ffmpeg pulseaudio-utils \
  gstreamer1.0-plugins-good gstreamer1.0-libav
```

You also need a sound server with a PulseAudio interface, which most systems have. Then:

```sh
git clone https://github.com/Chaba420/clipsel.git
cd clipsel
./start.sh
```

With an NVIDIA card and a matching FFmpeg, the graphics card does the encoding, otherwise the processor does. To go without a terminal, turn on “Show in application menu” in the settings and, if you like, “Start at login”. If you move the folder, turn them on again. If you close the terminal Clipsel runs in, it saves a running recording and quits.

`python3 tools/linux_paket.py ZIEL` builds the package, see [docs/ENTWICKLUNG.md](docs/ENTWICKLUNG.md) (in German).

</details>

## Privacy

- **Everything stays local.** Clipsel uploads nothing and collects no usage data.
- **It does not touch your games.** Clipsel only records the finished picture and loads no code into other programs.
- **Online only when you click.** That happens only with “Check for updates” in the settings.
- **Open source.** Anyone can check what the program does.

<details>
<summary><b>More about network, buffer and disk</b></summary>
<br>

- **Everything stays local.** Clipsel uploads nothing, has no accounts and collects no usage data.
- **Checking for updates.** Clipsel only connects when you click “Check for updates” in the settings. It then asks GitHub for the latest version. GitHub sees your IP address, as with any visit to a web page. If there is a new version, you can open the download page in your browser. Clipsel never checks at start or in the background, and never downloads or installs anything itself. Only one file in the program contains internet addresses, [clipping/update.py](clipping/update.py), and an automatic check keeps it that way.
- **It does not touch your games.** Clipsel records the finished picture through the interfaces of the operating system and loads no code into other programs.
- **The buffer is on your disk.** What can be seen and heard on the chosen screen goes there all the time, and older parts are deleted again. “Pause buffer” stops this. Depending on the quality, Clipsel writes at most 11 to 36 GB per hour, much less when little moves. A typical SSD can take that for many years. To go easy on it, choose “Only in full screen” or a lower quality.

**Other people in your clips.** Computer sound includes voices from Discord or the game, and they end up in the buffer and in the clip, along with everything on the screen, messages too. Tell the people you play with beforehand: secretly recording or sharing conversations is illegal in Germany and many other countries. If you don’t want that, turn off “Computer sound”. Watch a clip before you share it.

</details>

## Questions and answers

<details>
<summary><b>How do I get a new version?</b></summary>
<br>

Click “Check for updates” in the settings. There are no automatic updates. Download the new file from the download page and install it like the first time. On Windows the setup quits a running Clipsel itself; on Linux, quit it afterwards and start it again. If you use the ZIP file, quit Clipsel, delete the old folder and unpack the new one in the same place. Your clips and settings are kept. If you run from source, use `git pull` in the Clipsel folder.

</details>


<details>
<summary><b>Where are my clips?</b></summary>
<br>

In the folder `Clips` inside your videos folder. “Open folder” in the overview takes you there, and you can choose another folder in the settings.

</details>


<details>
<summary><b>How do I quit Clipsel?</b></summary>
<br>

Closing the window keeps Clipsel running in the background. To quit, choose “Quit Clipsel” in the settings. On Windows you can also right-click the icon next to the clock.

</details>


<details>
<summary><b>Why is my clip shorter than expected?</b></summary>
<br>

Right after the start, the buffer is not full yet. It also starts over when you change the picture source, resolution or frame rate, for example. If you record the active window, this happens whenever you switch windows.

</details>


<details>
<summary><b>How do I remove Clipsel?</b></summary>
<br>

In the settings, under “Program”, click “Uninstall Clipsel”.

**Windows:** You can also do this in the Windows settings under “Apps”. Clips, settings and temporary data stay, the latter two in `%APPDATA%\clipsel` and `%LOCALAPPDATA%\clipsel`. If you used the ZIP file, turn off “Start with Windows” in the settings, quit Clipsel and delete the unpacked folder.

**Linux:** Your system asks for your password, then Clipsel removes its temporary data and quits. Your clips are kept, and so are settings and stars, unless you check the box there. In a terminal, run `sudo apt remove clipsel`; the temporary data in `~/.cache/clipsel` then stays as well. If you run from source, delete the folder.

</details>


## Contributing and license

Bug reports, ideas and improvements are welcome in English or German, see [CONTRIBUTING.md](CONTRIBUTING.md). Clipsel is released under the [GNU General Public License, version 3](LICENSE). The Linux package contains no third-party programs; FFmpeg, GTK, WebKitGTK and Xlib come from your system. The Windows package includes FFmpeg, Python and the WebView2 Loader, among others. Their licenses and where to get the sources are in its `lizenzen` folder.

Two of these parts, the Visual C++ Runtime and the WebView2 Loader, both by Microsoft, come without source code. So that others may pass on Clipsel together with them, this permission applies in addition to the GPL:

> Additional permission under GNU GPL version 3 section 7: If you modify this Program, or any covered work, by linking or combining it with the Microsoft Visual C++ Runtime or the Microsoft WebView2 Loader (or a modified version of either), containing parts covered by the terms of their licenses, the licensors of this Program grant you additional permission to convey the resulting work.

Copyright © 2026–2027 Chaba420. Clipsel comes without any warranty, see sections 15 and 16 of the license. Names such as Discord, Minecraft, NVIDIA and Windows belong to their owners. Clipsel has no connection to them.

All games and clips in the pictures are examples drawn for this page.
