# Images from native programs through a newer ConPTY

Kittens draw images over the side channel pipe, but a native program such as
fastfetch, yazi, or chafa writes the graphics protocol to its console, and the
console host decides what reaches kitty. This note records what a newer console
host does with it. Nothing is decided yet.

## The test

A PowerShell 5.1 script, run as the window's program, wrote three placements of
`logo/kitty-128.png`, each followed by a line of text:

1. `a=T,f=100,t=f,C=1`, a file path, with kitty told not to move the cursor.
2. `a=T,f=100,t=f`, a file path, with kitty moving the cursor past the image.
3. `a=T,f=100` with the PNG sent directly in 4096 byte chunks, `m=1` then `m=0`,
   which is what `fastfetch --logo-type kitty` sends.

## Results

- The dist build, which loads the `conpty.dll` and `OpenConsole.exe` copied in
  from WezTerm (1.22.2502) through `sideloaded_conpty` in kitty/child.c: all
  three images displayed. The text after each one landed where kitty's cursor
  rules put it, and the prompt came back on the right line afterwards.
- The dev build, on the console host built into Windows (build 26300): no image
  at all. The escape codes never reach kitty, and no space was left for them.

## Not tested yet

- fastfetch itself, which is not installed here, and yazi or chafa.
- Resizing or scrolling with an image on screen. The console host repaints its
  own buffer, which has nothing where the image is, and may erase it.
- Editing at a PowerShell prompt next to an image.

## How it is shipped for now

- `make-dist.sh` copies the pair into `dist/kitty/kitty/launcher` from
  `CONPTY_DIR`, which defaults to a WezTerm install, and warns and carries on
  without them when they are not there. The installer ships whatever is in that
  folder.
- If the sideloaded `CreatePseudoConsole` fails before it has ever worked, kitty
  switches to the one in kernel32 for good, so a broken copy cannot stop shells
  starting.

## Still to do

- Take the pair from a pinned Microsoft release, for example the
  Microsoft.Windows.Console.ConPTY NuGet package, check its hash, and ship its
  MIT notice, rather than whatever WezTerm version is installed.
- It changes the console host for every shell, so the pwsh cursor flicker in
  [pwsh-cursor.md](pwsh-cursor.md) needs checking again.
