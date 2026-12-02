# vis for Neovim users

[vis](https://github.com/martanne/vis) is a small modal editor: vi-style keys,
plus multiple selections and the structural regular expressions of Plan 9's
`sam`. It is installed on every host (`nixos/default.nix`). For `prestonh`,
home-manager also ships a config that copies the Neovim setup
(`users/prestonh/programs/vis.nix` and `vis/visrc.lua`).

Upstream references, to keep open while learning:

- `vis -h`, `man vis`, and `:help` inside vis (lists every key binding, command
  and option for the running version)
- [vis manual page](https://martanne.github.io/vis/man/vis.1.html)
- Rob Pike, [Structural Regular Expressions](https://doc.cat-v.org/bell_labs/structural_regexps/se.pdf)
  (the idea behind `x`, `y`, `g`, `v`)
- [vis wiki: Differences from Vi(m)](https://github.com/martanne/vis/wiki/Differences-from-Vi(m))

## Modes

The modes are the ones you know: NORMAL, INSERT, REPLACE (`R`), VISUAL (`v`),
VISUAL LINE (`V`), and the `:` prompt. Motions, operators (`d`, `c`, `y`, `<`,
`>`, `gu`, `gU`, `~`), text objects (`iw`, `a(`, `i"`, ...), counts, registers,
marks, macros (`q`/`@`) and `.` all work like Vim.

What is missing compared with Neovim: `:s` exists but is discouraged (use
`:x/re/ c/text/`, below), `:g` is a different command here, and there is no
`textwidth` auto-wrap, no folding, no plugin manager and no LSP unless you add
one.

## Selections and multiple cursors

Everything in vis acts on *selections*; a cursor is a selection one character
wide. There can be many, and every operator applies to all of them at once.

| Keys | Effect |
| --- | --- |
| `<C-j>` / `<C-k>` | add a cursor on the line below / above |
| `<C-n>` (visual) | select the next match of the current selection (like `*` but additive) |
| `<C-x>` (visual) | skip this match, go to the next one |
| `<C-p>` (visual) | remove the primary selection |
| `+` / `-` | rotate selections forward / backward |
| `<Tab>` / `<S-Tab>` (visual) | left- / right-align selections by padding with spaces |
| `<Escape>` (normal) | drop every selection except the primary one |
| `_` (visual) | trim leading and trailing whitespace from selections |
| `I` / `A` (visual) | put a cursor at the start / end of every selected line |
| `m` / `M` | save / restore the set of selections |

Example: rename a local variable in a function. Put the cursor on it, `viw` to
select it, press `<C-n>` until every occurrence is selected (`<C-x>` to skip
one), then `c` and type the new name once.

## Structural regular expressions

Commands at the `:` prompt take an address and act on it. Instead of working
line by line, `x` and `y` *cut the text into selections* that later commands
act on:

| Command | Meaning |
| --- | --- |
| `x/re/` | select every match of `re` in the range (default: whole file in normal mode, the selection in visual mode) |
| `y/re/` | select the text *between* matches (complement of `x`) |
| `g/re/` | keep only the selections that contain a match |
| `v/re/` | keep only the selections that do *not* contain a match |
| `c/text/` `i/text/` `a/text/` | change / insert before / append after each selection |
| `d` | delete each selection |
| `\|cmd` | pipe each selection through a shell command, replace it with the output |
| `>cmd` `<cmd` `!cmd` | send selection to / read output from / run a shell command |

Commands chain, and with no trailing command the result is left as selections
for you to keep editing by hand. Some recipes, with their Neovim equivalents:

| Neovim | vis |
| --- | --- |
| `:%s/foo/bar/g` | `:x/foo/ c/bar/` |
| `:%s/\<foo\>/bar/g` (only in lines with TODO) | `:x/.*\n/ g/TODO/ x/\<foo\>/ c/bar/` |
| `:g/DEBUG/d` | `:x/.*\n/ g/DEBUG/ d` |
| `:v/keep/d` | `:x/.*\n/ v/keep/ d` |
| visual select, `:s/^/# /` | `V` (lines), `:x/^/ i/# /` — or `V`, `I`, then `i# ` |
| select every `foo` and edit by hand | `:x/foo/` then `c`, `i`, `a`... with all cursors |
| `:%!sort` | `:%\|sort` (a bare `:\|sort` in normal mode only pipes the character under the cursor) |
| `gq` | `gq` in visual mode (mapped to `:\|fmt -w 80`) |

`x/.*\n/` ("every line") is the most common first step. Regexes are POSIX
extended; `\<`/`\>` are word boundaries.

## What the config sets up

Neovim setting → vis (see `users/prestonh/programs/vis/visrc.lua`):

| Neovim | vis |
| --- | --- |
| `set number` | `numbers` on in every window |
| `tabstop=2 softtabstop=2 shiftwidth=2`, `expandtab` | `tabwidth 2`, `expandtab on` |
| `FileType java` → 4-wide tabs | same, via a `WIN_OPEN` handler |
| `textwidth=80` | no auto-wrap in vis; `gq` (visual) reflows to 80 columns with `fmt` |
| `clipboard^=unnamed,unnamedplus` | `y`/`d`/`c`/`p`/`P` use the `"+` register when `vis-clipboard --usable` succeeds (graphical sessions with xsel/xclip/wl-clipboard, macOS, WSL with `wslclip`, which ph-nixos-wsl gets from `nixos/wsl-clipboard.nix`); otherwise the default register |
| treesitter indent | `autoindent on` (keeps the previous line's indent; nothing smarter) |
| tmux `escape-time 10` | `escdelay 10` |
| `<M-h/j/k/l/\>` tmux navigation | handled by tmux directly: its `is_vim` check doesn't match vis, so tmux moves panes itself. Use `<C-w>j` / `<C-w>k` to cycle vis windows |

## Neovim plugins and their vis counterparts

| Neovim plugin | In vis | Notes |
| --- | --- | --- |
| nvim-treesitter (highlight) | built-in | LPeg lexers for ~150 languages, chosen by the bundled `filetype` plugin. No lexer for Nushell or Move. |
| nvim-treesitter (indent) | built-in, partial | `autoindent` only |
| nvim-cmp | built-in | `<C-n>` in insert mode completes the word (from the file), `<C-x><C-f>` completes a file name. The Neovim config had no cmp sources set up, so this covers what it did. |
| telescope.nvim | plugin: [vis-fzf-open](https://codefloe.com/mcepl/vis-fzf-open) | `:fzf`, `<C-p>` or `<Space>ff`. In fzf: `<Enter>` edit, `<C-s>` split, `<C-v>` vsplit. No live-grep; use `:!rg pattern` or `rg` in another pane. |
| neo-tree.nvim | built-in, partial | `:open` with no file (or `:open dir/`) lists files in a `vis-menu` picker; `:fzf` for fuzzy search. No tree sidebar. |
| vim-tmux-navigator | not needed | tmux handles `M-h/j/k/l` itself when vis is focused (see above) |
| copilot.vim | no equivalent | |
| obsidian.nvim | no equivalent | Markdown is highlighted; there is no note/vault tooling |

The plugin is fetched with `pkgs.fetchgit` at a pinned rev in
`users/prestonh/programs/vis.nix` and linked to
`~/.config/vis/plugins/vis-fzf-open`. To add another plugin from the
[vis wiki Plugins page](https://github.com/martanne/vis/wiki/Plugins), add
another pinned fetch there, link it under `vis/plugins/<name>` and
`require('plugins/<name>')` in `visrc.lua`.

## Other everyday differences

- `:e file`, `:w`, `:q`, `:wq`, `:split`, `:vsplit`, `:new` work. `:open` with
  no file opens a picker. Windows cycle with `<C-w>j`/`<C-w>k` (`<C-w>h`/`l`
  are aliases), not by direction.
- `u` / `<C-r>` undo/redo; `g-` / `g+` walk the undo history by time, as do
  `:earlier` / `:later`.
- `:set numbers off`, `:set tabwidth 4`, ...; `:help` lists every option.
- Lua errors in `visrc.lua` appear in a split at the bottom; `:help` shows key
  bindings, including the ones this config adds.
