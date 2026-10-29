# Decisions

Why some of the Windows choices are the way they are. Read this for the reasoning behind a choice. The code and the other docs say what the system does.

## Frosted glass via a composition effect graph

The material is built as a Windows.UI.Composition effect graph: the glass r/unixporn's terminals show, Hyprland's blur with its default settings. A host backdrop brush, which arrives blurred by the shell, goes through one colour matrix that does Hyprland's vibrancy (saturation times 1.17), contrast (0.89) and brightness (0.82), and a noise texture is composited over it at 1.17 percent. The tint is not in the graph but a colour layer of its own above it, so a change of colour or opacity never rebuilds the graph.

Until 2026-10-29 the graph was the recipe WinUI's AcrylicBrush uses, which matched Windows Terminal to a fraction of a percent in brightness. It went because acrylic is not glass. Its luminosity blend swaps the light of whatever is behind for one flat grey and its colour blend forces the tint's hue over that, so on the user's PC it read as solid at any opacity, and they had turned blur off for it on 2026-10-23. They asked for proper glass as r/unixporn does it, and chose this graph over the acrylic fog from side by side shots of a test kitty over the same backdrop.

Acrylic in turn replaced the DWM system backdrop the port used before, DWMWA_SYSTEMBACKDROP_TYPE set to DWMSBT_TRANSIENTWINDOW. DWM renders that with maths of its own, and it needed two workarounds the effect graph does not. It went opaque on focus loss unless WM_NCACTIVATE reported the frame active unconditionally, and it showed a stale cropped piece of wallpaper after every maximize unless the attribute was toggled off and on to force a resample. Neither is needed now.

The graph is described through IGraphicsEffectD2D1Interop, a small COM object the file implements by hand rather than pulling in Win2D. Its property values go to D2D as they are: the matrix as twenty floats in D2D's 5x4 layout, a row per input channel and a last row of constants, the alpha mode as D2D's own enum value, and the clamp as a boolean.

The effect graph runs against mingw, which is the port's toolchain. Its headers carry only a fraction of the composition interfaces and none of the D2D effect class ids, so the file declares the five interfaces and five class ids it needs. Direct2D has no C bindings at all, but its enums and property indices compile as C and that is all the graph uses from it. Nothing calls into D2D and nothing links against d2d1.

## The window has no redirection surface

A composition tree always draws above the window's redirection surface, so an acrylic sprite on an ordinary window would cover the terminal. The window takes WS_EX_NOREDIRECTIONBITMAP so it has no such surface, and every pixel comes from the composition tree instead: the acrylic underneath, the OpenGL output above it in a composition swapchain. This is the shape Windows Terminal uses, and for the same reason.

OpenGL reaches the swapchain through WGL_NV_DX_interop2, an extension AMD and NVIDIA ship and Intel does not reliably. kitty renders through bind_framebuffer_for_output, which rebinds framebuffer 0 every frame, so the renderer is untouched. Each present blits framebuffer 0 into a canvas, an ordinary D3D11 texture registered with GL, flipping Y because OpenGL puts the origin at the bottom left and a DXGI texture puts it at the top left, and D3D then copies the canvas into the swapchain's current back buffer and presents. When the interop extension is missing the window falls back to glass, transparent with no material.

GL used to draw into the swapchain back buffer directly, registered with the interop once. On NVIDIA (driver 592, RTX 4060 laptop) that showed the material and nothing of the terminal: GL read back what it drew, but none of it was presented, while a D3D clear of the same buffer was. Most likely the interop stays on the buffer it was handed while the flip model swapchain puts a different one behind buffer 0 at every present. The canvas costs one GPU copy a frame and does not depend on how a driver treats swapchain buffers.

Windows.UI.Composition also refuses to activate on a thread with no DispatcherQueue, and reports that as a bare access denied from RoActivateInstance. One queue is made for the thread and never released, because releasing it when a window closes leaves the next window unable to make another.

## The swapchain content is never scaled

The content surface brush is CompositionStretch.None, top left aligned. The swapchain buffer and the composition visual sit on different clocks, so a live resize leaves them disagreeing by a frame, and the default Fill stretch turned that into the terminal content pulsing larger and smaller for the length of the drag. With no stretch a stale frame simply does not reach the new edge, and the acrylic shows through there for the one frame before kitty repaints. DXGI_SCALING_NONE on the swapchain would have been the other lever, but a composition swapchain rejects it with DXGI_ERROR_INVALID_CALL.

The swapchain also queues at most one frame, through IDXGIDevice1 SetMaximumFrameLatency. The default is three, and during a resize both the size events and the repaint timer present rapidly, so the compositor showed frames a few behind. While the prompt reflowed that read as the cursor jittering between recent positions.

## The live resize repaint uses a multimedia timer

SetTimer raises any interval below USER_TIMER_MINIMUM, ten milliseconds, up to that floor, and WM_TIMER coalescing pulls it lower, so a repaint driven by it was pinned near eighty frames a second on a faster panel. DwmFlush and the composition swapchain present were both measured at the full refresh rate, so the timer was the only thing in the way. The repaint runs off timeSetEvent at one refresh period instead, which fires below the ten millisecond floor on its own thread and posts a message the modal resize loop pumps, coalesced so a slow frame never backs the queue up. SetTimer stays as the fallback when winmm is unavailable.

## Matching the Windows Terminal tint strength

Terminal renders acrylic through the AcrylicBrush, whose GetTintOpacityModifier never applies the configured opacity literally. It scales the opacity by a factor derived from the tint's brightness, about 0.86 for a background as dark as the default, so its eighty percent is really nearer sixty nine. The same modifier sets the tint layer over the glass here, so with blur on the material carries the same discounted tint and kitty paints no background of its own. platform_bg_alpha returns zero on that path so the default cells stay transparent and the material shows through. With blur off there is no material, kitty paints its own background, and platform_bg_alpha applies the same modifier so the number still means what Terminal means by it. Without the discount kitty is visibly the darker of the two at an identical setting.

## With blur on, the glass is always frosted and the opacity is its tint

Asked for on 2026-10-28, from an example off Linux: an opacity of 1 should look like glass fogged over, not like a solid window. On Linux a terminal's blur comes from the compositor and is always full; the terminal's opacity only says how much of its background colour lies over it. That is how it works here. The tint layer takes the colour and discount kitty gives its own background with blur off, so background_blur only frosts what is behind and changes nothing else, and at an opacity of 1 the tint is about 85 percent over a dark background: fogged over, never solid. For sharp, clear glass background_blur goes back to 0.

The first answer, on 2026-10-28, was a fog: the opacity faded the acrylic in over a clear layer, the tint alone over the sharp desktop, since Windows gives no way to blur the backdrop less. It was never installed in the user's kitty, and side by side with this glass on 2026-10-29 its weak points showed. Half way along, a page behind read sharply through the terminal's own text, since a thin share of the sharp layer is enough to carry edges, and near the top the acrylic flattened everything behind to grey.

## Running MSYS2 and Cygwin shells on a Cygwin pty

These shells run through a bridge on a real Cygwin pty rather than on a pseudoconsole. conhost redraws whatever passes through it on its own frame cadence, eats the synchronized update markers an application sends, and splits one logical redraw across frames. A shell that repaints its line aggressively, which is what zsh with syntax highlighting, autosuggestions, and powerlevel10k does, then shows cursor bouncing and flicker that no amount of work on the kitty side can remove, because the damage happens before kitty sees the bytes.

Running the shell on a Cygwin pty and passing the bytes over plain pipes is the architecture mintty uses, and it makes those artifacts disappear. The cost is a second process and a dependency on the MSYS2 Python, so the bridge is used only when every piece it needs is present and `KITTY_NO_CYGWIN_PTY=1` turns it off.

## The bridge drops stale mouse motion

Writing to the cygwin pty master blocks until the child drains it, and it does that even with O_NONBLOCK set, which cygwin ignores for this write. So a child that consumes input slowly stalls the input pump, and every stall lets more input pile up, which makes the next write block longer again. Measured with the mouse-demo kitten, a single write grew from 118ms to 2.6 seconds as the backlog went from 15 mouse reports to 241, and the window appeared to hang every few mouse movements. Only msys and cygwin shells show it, because only they go through the bridge.

Buffering the overflow was tried first and changed nothing, since the block is in the write itself rather than in a retry loop around it. What works is not sending the child input it would only throw away. When several mouse motion reports are queued, all but the newest are dropped, because only the current pointer position means anything. Presses, releases and scroll are never dropped.

The cost is that the bridge now reads the stream rather than only relaying it. It already did that for the resize sequence, and this is the second exception, so the file is no longer a byte for byte pipe. The risk is that the pattern it matches, ESC [ < digits ; digits ; digits and M or m, could in principle appear in pasted binary input and be dropped. A transparent relay cannot fix this though, because deciding that a run of positions is obsolete requires knowing they are mouse motion.

## Kittens over pipes rather than a pseudoconsole

A kitten is a VT program talking to kitty, so there is nothing for a pseudoconsole to do except get in the way. Running kittens on one made conhost rewrite their escape codes, which showed as flicker, and left kitty without an EOF when the kitten exited, so its window stayed open. Plain pipes fix both.

## Kittens refuse to run outside kitty on Windows

A kitten started from another terminal exits with a message instead of trying. On Windows it depends on kitty's own input and output path, and without it the failures are strange rather than obvious, such as a mouse that emits junk on movement or a full screen kitten that draws nothing. Making each of those work in a foreign console is a large amount of work for something nobody asked for, and a clear refusal is more useful than a partial success.

It exits rather than returning an error because several kittens use the loop before checking the error they were handed, so returning one surfaced as a nil dereference inside the kitten.

## Asking for a 1 ms timer resolution in both processes

Windows rounds every wait shorter than 15.625 ms up to that, for a process that has not asked otherwise, and the port waits on the keystroke path in three places. Raising the resolution is the whole fix for most of the port's typing latency.

kitty and the pty bridge each ask separately, which looks redundant and is not. The request has been per process since Windows 10 2004, and a test with a helper process holding 1 ms confirmed the Cygwin side still measured 15.5 ms until it asked for itself.

The alternative was to leave the resolution alone and shorten the sleeps, which does nothing, since the rounding is applied to whatever is asked for.

## Anything packaged is built without -march=native

setup.py's build action compiles with `-march=native -mtune=native`, which is
right for a local build and wrong for anything anyone else runs. The binary
uses whatever instructions the build machine happened to support, so on an
older CPU it dies with 0xC000001D, illegal instruction, and no message at all.
It is a confusing failure to receive: `kitty --version` still works, because
the launcher answers that itself before loading the extension that crashes.

make-dist.sh passes `--portable` for that reason. Upstream reaches the same
conclusion in its linux-package and linux-freeze actions, which build with
native optimizations off, and the Windows packaging simply never did the same.

This was not a CI problem, though CI is where it surfaced. An installer built
on any machine would crash on a CPU older than that machine's, so every package
produced before this was safe only by luck.

## Static shims are what goes on PATH

`<install>\bin` holds two small statically linked forwarders rather than the real executables. An earlier version put `<install>\kitty\launcher` on PATH directly, which also exposed the MinGW runtime DLLs sitting next to the binaries to every other process on the system. It broke unrelated MinGW toolchains, whose compilers resolve their own runtime DLLs through PATH and loaded mismatched copies, with a failure that looks nothing like a PATH problem.

## The Windows 11 Explorer entry needs a package

Classic registry verbs under HKLM are enough on Windows 10, and Windows 11 shows them only under "Show more options". Its main menu reads packaged commands, so the entry there comes from a sparse MSIX carrying an IExplorerCommand implementation, signed with a certificate the build creates once and the installer trusts. This is heavier than a registry key and there is no lighter option that puts an entry in the menu users actually see.

## Keeping WS_CAPTION and hiding the frame

Custom frame apps on Windows keep WS_CAPTION so the window still snaps, maximizes with an animation, and shows a taskbar menu, then hide the frame by handling WM_NCCALCSIZE. Dropping WS_CAPTION was tried. It did not stop DWM from painting a caption in the glass transparency mode, so it gained nothing and put the normal window behaviour at risk.

## Caption buttons follow the redirection surface

They are a WS_CHILD layered window in every mode except acrylic. A child composites into its parent's redirection surface and moves as one surface with it, so DWM animates it in step through minimize and maximize where a top level popup jumps ahead to the final position. The acrylic path removes the redirection surface, so a child there has nowhere to draw and the buttons vanish. On that path they are an owned popup, which carries its own surface. The popup cannot desync from the parent animation because the acrylic path disables those animations anyway, with DWMWA_TRANSITIONS_FORCEDISABLED, since they are DWM scaling a snapshot the material cannot follow.

## Blur behind with an empty region, for the glass mode

Transparent with blur off still uses DwmEnableBlurBehindWindow with an empty blur region, which gives per pixel alpha with no blur of its own and without extending the window frame. A plain Win32 window is opaque whatever the framebuffer alpha is, so it is still needed there. The blur mode does not use it, because that path has no redirection surface and takes its transparency from the composition tree. Two other approaches failed first. DwmExtendFrameIntoClientArea, the sheet of glass trick, makes DWM paint its own caption over the custom one. Turning off DWM non client rendering to hide that caption forces the classic Windows 98 frame in every mode.

## Layered at 254 while see-through, so videos behind keep playing

Browsers decide that a window is covered from its styles alone, and a window lets them see through it only by being layered below full alpha (see docs/windows-internals.md). The other ways through their test all cost something real. A colour key makes every pixel of that exact colour a hole that clicks fall through. WS_EX_TRANSPARENT makes the whole window click-through. A tool window leaves the taskbar and Alt+Tab. A window region that is not a plain rectangle loses the Windows 11 rounded corners. An alpha of 254 dims the window by one step in 255, which cannot be seen. Measured with a video in Chrome behind a covering kitty, it took Chrome from hidden with the video paused to visible at the full 30 frames a second, in the glass mode and the acrylic one, with both looking as before. The window is only layered while the desktop shows through: behind a solid kitty, or the panorama, the browsers still stop drawing what nobody can see.

## The maximized size is not saved as the window size

Closing a maximized window used to save the full screen size, so the next launch opened maximized and then restored to full screen. The port records the window size only while the window is not maximized, so it always holds the last real size to restore to.

## No close confirmation by default

Windows terminals close without a prompt. The default also mattered while the confirmation kitten was broken, because it left an empty config unable to close at all. The kitten works now, and the default stays 0 to match how Windows terminals behave. A user who wants a prompt can set `confirm_os_window_close`.

## Ctrl+click opens a link, alongside upstream's Ctrl+Shift+click

Windows Terminal and the GNOME terminals open a link on Ctrl+click, so that is the binding a Windows user tries first. Upstream binds Ctrl+Shift+click instead, which is left in place, as is the plain click. The two are added rather than swapped, because they use different triggers and nothing else was bound to Ctrl+click.

The press is discarded in grabbed mode, mirroring what upstream does for Ctrl+Shift. The release is what opens the URL, so a program holding the mouse must not also receive the press, or it acts on the click as well.

## Ctrl+C and Ctrl+V copy and paste, alongside upstream's Ctrl+Shift

Ctrl+C and Ctrl+V are copy and paste in Windows Terminal and conhost, so they are what a Windows user presses. Without a binding kitty sends them to the program as ^C and ^V, which copies nothing, and pastes only at a PowerShell prompt because PSReadLine reads the clipboard itself on ^V. Inside Claude Code, vim or ssh nothing happens.

Ctrl+C uses `copy_or_noop`, which copies when there is a selection and otherwise lets the key through, encoded for whatever keyboard mode the program asked for, so the interrupt still works. `copy_or_interrupt` was not used because it always writes a legacy ^C. Ctrl+V gives up the literal ^V, which vim uses for visual block; Windows Terminal makes the same trade, vim on Windows accepts Ctrl+Q instead, and `map ctrl+v` in kitty.conf restores it.

## The primary selection lives inside kitty

Windows has no primary selection, and the backend used to answer a read of it with the system clipboard. Middle click therefore pasted the clipboard, which is how kitty behaves on macOS, while kitty still claimed to have a selection of its own. A read of the primary selection is now answered as a self offer, the signal the X11 and Wayland backends give when kitty itself owns the selection, so kitty serves what it stored when text was selected. Middle click pastes the last selection, as it does on Linux. Nothing else on the system can see that selection, which is the cost of having it at all on Windows.

The same function answered a request for the list of clipboard types with the clipboard text. kitty grants that request without asking the user, because on other platforms the answer holds only type names, so any program whose escape codes reach kitty could read the clipboard unprompted. It now lists `text/plain` when the clipboard holds text and nothing otherwise.

## PowerShell's location is copied into its process

kitty finds the directory for a new tab or window by reading the shell's process directory. PowerShell's `Set-Location` never changes that, deliberately, since one process can host several runspaces, so after a `cd` new tabs still opened where the shell started. The prompt in the PowerShell integration now sets `[Environment]::CurrentDirectory` to the current file system location. The cost is the one every other shell already has: the shell holds its current directory open, so it cannot be deleted while a prompt sits in it. Emitting OSC 7 was the alternative, but kitty ignores OSC 7 on Windows today, and whether the console host passes it through has not been tested. `no-cwd` in `shell_integration` turns the copy off.
