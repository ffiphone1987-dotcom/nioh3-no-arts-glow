# No Samurai Arts Proficiency Glow or Trail v1.4 Final

Source and build instructions for the Windows release on Nexus Mods. This cosmetic mod hides the white Samurai Arts Proficiency weapon coating, trails, hit particles and ready effects. Regular weapon swings and elemental imbue trails use the original game data.

[Nexus Mods release page](https://www.nexusmods.com/nioh3/mods/192)

## Source files

- `build_release.py` generates the archive patch and packages the release. All changes to the effect data are defined in this file.
- `installer/Install or remove.cmd` opens the PowerShell installer beside it.
- `installer/Install or remove.ps1` contains the installation, verification and removal logic.
- `installer/Read me.txt` is the player documentation included in the release.

The batch launcher passes `-ExecutionPolicy Bypass` to its PowerShell process for that session. The installer reads Steam's library locations if needed, validates the selected archive and indexes, makes a local backup, and verifies the replacement before and after the swap. The removal option restores the verified backup. Both scripts run offline. The mod loads as game archive data when Nioh 3 starts.

## Build the Nexus ZIP

1. Use a Windows Steam installation of Nioh 3 **2.02**, Steam build **25297068**.
2. Use **Python 3.12.14 with zlib 1.3.2** to reproduce the exact ZIP hash below. The builder uses Python's standard library.
3. In PowerShell, open this folder and run the following. Substitute the folder containing your own `Nioh3.exe`.

   ```powershell
   python .\build_release.py --game-dir 'D:\SteamLibrary\steamapps\common\Nioh3'
   ```

The build reads `archive_03.bin`, `lfm_order_03.bin` and `load_inf_03.bin` from the game's `archive` folder. For a recognized modded installation it reads the verified stock backup `archive_03.bin.no-arts-v1.5.original` in place of the active bundle. It checks all three input hashes before building. The build leaves the game installation intact. Supply `--output` to choose another output path if the default ZIP already exists.

The output is `dist/Nioh 3 - No Arts Glow or Trail v1.4 Final.zip`. It contains the generated `Archive patch.json` and the three files under `installer/`. The builder verifies the patched archive and the final ZIP. The ZIP entry timestamps are fixed to the published values so file modification times in a checkout do not affect the checksum.

To check the ZIP independently in PowerShell, run:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\dist\Nioh 3 - No Arts Glow or Trail v1.4 Final.zip'
```

Expected SHA-256 for the release ZIP

```text
249faa65112e40eef2940a0d2788c85892677965108957754a61ab872998b0da
```

Expected SHA-256 for the installed `archive_03.bin`

```text
6152da7d9b85d58ea92cbace36605a37e29dd659bc932e75d58f2acdd7bd64c3
```

## Inspect or test the installer

With the game closed, extract the reproduced ZIP and open `Install or remove.cmd`. Choose **I** to install or **R** to restore the stock archive. The installer can also verify an existing install through its `Verify` action. For a safe test outside Steam, use a temporary folder with a placeholder named `Nioh3.exe` and copies of the three stock archive files under `archive/`. Pass that temporary folder explicitly as `-GamePath`. The installer checks for a running Nioh 3 process before it writes.
