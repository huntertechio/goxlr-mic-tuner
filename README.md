# GoXLR Mic Tuner

A Windows app with two automatic tests for a GoXLR microphone: make your voice sound like a podcast, and keep your speakers out of an open mic. Powered by Huntertech.

## The two tests

Each test has its own tab. The program's own voice tells you when to talk. Run **Podcast voice** first, then **Block my speakers**. Each changes only its own settings, saves them to a mic profile called `NoBleed`, and puts everything back if it fails.

### Podcast voice

Tunes EQ, compressor, de-esser and mic gain.

1. Pick a style: **Natural**, **Warm** or **Clear**.
2. Read the on-screen text three times: with your current settings, with processing off, and with the new settings.
3. The app searches hundreds of thousands of combinations in software against your voice.
4. The result is saved only if your third reading scores better than your first.
5. **Play before** and **Play after** compare the two, matched in loudness. After switching style, "after" is a software preview.

### Block my speakers

Finds the loudest speaker volume the noise gate can block, then sets both.

1. Talk normally, then quietly, then stay silent.
2. Your quiet words set the highest usable gate.
3. Test audio plays at streaming loudness (-14 dBFS) while the app searches for the loudest volume that gate blocks.
4. It sets the gate, and the GoXLR fader for the channel chosen under **Play test audio to**. The physical speaker knob is never touched.

## Also in the app

- Health strip for the GoXLR Utility, its API and the device.
- Live input faders and level meter, with suggestions.
- Draggable mic chain (gain, gate, compressor, de-esser, EQ).
- Side panel during a test showing each change and before against after.
- **Load NoBleed** and **Restore original**.

## Requirements

- Windows and a GoXLR.
- [GoXLR Utility](https://github.com/GoXLR-on-Linux/goxlr-utility) running. Quit the official GoXLR App, which shuts the Utility down. The app uses its API on `localhost:14564`.
- Mic routed to **Broadcast Stream Mix**, with nothing else routed there.
- Python 3.12 to build from source.

## Build and run

```powershell
.\build.ps1
.\dist\GoXLRMicTuner.exe
```

From source, after the first build: `.\.venv\Scripts\python.exe src\app.py`

## Privacy

- Recordings of your voice stay in memory and are never saved.
- Test reports (settings and levels) are written to `runs/`, and your first-run mic profile to `backup/`. Both are ignored by git.
- The app talks only to the local GoXLR Utility API.

## Limits

- A gate only removes speaker sound while you are not talking. While you speak, some still gets in.
- Only the chosen output channel is tested. Louder audio on other channels can still leak.
- The voice score and software search are estimates of how the GoXLR behaves, and can be optimistic. Trust your ears.
- Early software, tested on a single setup.

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md): free to use, change and share for noncommercial purposes. Commercial use needs permission from Huntertech.io.

The Huntertech name and logo are not covered by this license.
