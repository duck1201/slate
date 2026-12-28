# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org).

## [1.0.3] - 2026-12-27

### Fixed

- A long option name no longer pushes the thumbnails out of their column. It wraps, and is read in full.
- A page that redraws itself on a click keeps its font, in the window and in the saved HTML. It used to fall back to the
  font of the system, and everything shrank a little.
- An option chosen right after the window opens or changes size fills its place.
- Opening a second window no longer throws away the picture the first one is drawing.
- Publishing tells the session about requests nobody read, and when no session is waiting on the page. A session that had
  stopped waiting went on without knowing it was asked for something.

## [1.0.2] - 2026-12-26

### Added

- On Windows, the mark of Slate on the program, the window, the taskbar and the installer.

### Fixed

- On Windows, updating or removing works with the window open or a session waiting, and removing takes the Claude Code skill
  along. Your pages stay.

## [1.0.1] - 2026-12-26

### Added

- Packages for Debian, Ubuntu, Fedora and openSUSE, and an AppImage that brings its own WebKit.
- Experimental installers for Windows and macOS.

### Fixed

- Slate finds itself again when it runs from an AppImage, and what it opens does not inherit the libraries of the image.
- On Windows, the files of WebView2 no longer land beside the program.

## [1.0.0] - 2026-12-26

First public release.

### Added

- A window of its own for the HTML pages Claude Code makes, with version history, comparison and restore.
- Asking for a change on the page itself: click, circle a region, draw, or replace a text in place. The request reaches the
  session with a photo, the likely lines of code and the context.
- Options side by side, and questions answered while looking at the page.
- Saving a page, or every screen of it, as PDF, images or a single HTML file.
- Pages that remember what was typed and checked, a trash with permanent deletion, and handing a page to another session.
- Interface and commands in English and Portuguese.

### Security

- Pages run isolated: no internet, no access to files or to each other. This also holds while a cover, PDF or image is drawn.

[1.0.3]: https://github.com/duck1201/slate/releases/tag/v1.0.3
[1.0.2]: https://github.com/duck1201/slate/releases/tag/v1.0.2
[1.0.1]: https://github.com/duck1201/slate/releases/tag/v1.0.1
[1.0.0]: https://github.com/duck1201/slate/releases/tag/v1.0.0
