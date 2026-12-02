-- vis config for prestonh, managed by home-manager (users/prestonh/programs/vis.nix).
-- Mirrors the Neovim setup in users/prestonh/programs/neovim.nix where vis
-- supports it. Tutorial for Neovim users: docs/vis.md.

-- Standard vis runtime: themes, lexers, and the bundled plugins
-- (complete-word <C-n>, complete-filename <C-x><C-f>, filetype detection, ...).
require('vis')

local paths = require('nix-paths')

-- Telescope stand-in: `:fzf` (and <C-p> / <Space>ff below) fuzzy-opens a file.
-- <Enter> edits, <C-s> opens in a split, <C-v> in a vertical split.
local fzf_open = require('plugins/vis-fzf-open')
fzf_open.fzf_path = paths.fzf
fzf_open.fzf_args = "--height=40% --reverse"

-- set clipboard^=unnamed,unnamedplus: yank/delete/change/put go through the
-- system clipboard register ("+) when vis-clipboard can reach one (X11 via
-- xsel/xclip, Wayland, WSL wslclip, macOS). Headless servers keep the plain
-- default register.
local function clipboard_usable()
	local ok = os.execute('vis-clipboard --usable >/dev/null 2>&1')
	return ok == true or ok == 0
end

vis.events.subscribe(vis.events.INIT, function()
	vis:command('set autoindent on')    -- closest thing to treesitter indent
	vis:command('set escdelay 10')      -- matches tmux escape-time

	local m = vis.modes

	if clipboard_usable() then
		for _, mode in ipairs({ m.NORMAL, m.VISUAL, m.VISUAL_LINE }) do
			vis:map(mode, 'y', '<vis-register>+<vis-operator-yank>')
			vis:map(mode, 'd', '<vis-register>+<vis-operator-delete>')
			vis:map(mode, 'c', '<vis-register>+<vis-operator-change>')
			vis:map(mode, 'p', '<vis-register>+<vis-put-after>')
			vis:map(mode, 'P', '<vis-register>+<vis-put-before>')
		end
	end

	-- Fuzzy file finder (telescope find_files)
	vis:map(m.NORMAL, '<C-p>', ':fzf<Enter>')
	vis:map(m.NORMAL, ' ff', ':fzf<Enter>')

	-- textwidth=80 has no vis equivalent; reflow the selection to 80 columns.
	vis:map(m.VISUAL, 'gq', ':|' .. paths.fmt .. ' -w 80<Enter><Escape>')
	vis:map(m.VISUAL_LINE, 'gq', ':|' .. paths.fmt .. ' -w 80<Enter><Escape>')

	-- vim-tmux-navigator: nothing to map. The tmux `is_vim` check does not
	-- match vis, so tmux handles M-h/j/k/l/\ itself and moves between panes.
	-- Inside vis, <C-w>j / <C-w>k cycle between vis windows (splits).
end)

-- set number / tabstop=2 softtabstop=2 shiftwidth=2 / expandtab
vis.events.subscribe(vis.events.WIN_OPEN, function(win)
	win.options.numbers = true
	win.options.tabwidth = 2
	win.options.expandtab = true

	-- FileType java autocmd: 4-wide tabs, still expanded.
	if win.syntax == 'java' then
		win.options.tabwidth = 4
	end
end)
