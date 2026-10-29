//========================================================================
// Frosted glass for the OpenGL window.
//
// The material is built as a Windows.UI.Composition effect graph: the backdrop
// the shell hands out blurred, softened the way Hyprland softens its blur, as
// r/unixporn's glass terminals show it. It replaces the DWM system backdrop
// the port used before and, since 2026-10-29, WinUI's AcrylicBrush recipe,
// whose luminosity blend made the window read as solid.
//
// The window gets no redirection surface, and the composition tree holds three
// layers: the glass, the tint over it as see-through as the opacity says, and
// the OpenGL output above both in a composition swapchain. See
// win32_acrylic.c for why it has to be that way.
//========================================================================

#pragma once

// Everything here is a no-op unless the window is transparent with blur on.
// Failure at any step leaves the window on the plain path with no glass,
// never in a half-built state.
bool _glfwWin32AcrylicCreate(_GLFWwindow* window);
void _glfwWin32AcrylicDestroy(_GLFWwindow* window);
bool _glfwWin32AcrylicActive(_GLFWwindow* window);

// Tint colour and opacity as kitty configured them, before any WinUI discount.
// The tint layer applies that discount itself.
void _glfwWin32AcrylicSetTint(_GLFWwindow* window, unsigned int rgb, float opacity);

// Must run with the GL context current. Registers with GL the canvas that
// each frame is copied through on its way to the swapchain.
bool _glfwWin32AcrylicBindFramebuffer(_GLFWwindow* window);

void _glfwWin32AcrylicResize(_GLFWwindow* window, int width, int height);
void _glfwWin32AcrylicPresent(_GLFWwindow* window);
