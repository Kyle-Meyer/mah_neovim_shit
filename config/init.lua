require "core"

local custom_init_path = vim.api.nvim_get_runtime_file("lua/custom/init.lua", false)[1]

if custom_init_path then
  dofile(custom_init_path)
end

require("core.utils").load_mappings()

local lazypath = vim.fn.stdpath "data" .. "/lazy/lazy.nvim"
-- bootstrap lazy.nvim!
if not vim.loop.fs_stat(lazypath) then
  require("core.bootstrap").gen_chadrc_template()
  require("core.bootstrap").lazy(lazypath)
end

dofile(vim.g.base46_cache .. "defaults")
vim.opt.rtp:prepend(lazypath)
require "plugins"

vim.opt.clipboard = 'unnamedplus'

vim.api.nvim_set_keymap("v", "<C-c>", '"+y', { noremap = true, silent = true })
-- Paste from clipboard in normal mode (Ctrl+V)
vim.api.nvim_set_keymap("n", "<C-v>", '"+p', { noremap = true, silent = true })
-- Paste from clipboard in insert mode (Ctrl+V)
vim.api.nvim_set_keymap("i", "<C-v>", '<C-o>"+p', { noremap = true, silent = true })

vim.opt.tabstop = 3       -- Number of spaces that a Tab counts for
vim.opt.shiftwidth = 3    -- Number of spaces for each level of indentation
vim.opt.expandtab = true  -- Use spaces instead of tabs

-- Load clangd LSP configuration
-- require("lsp.clangd")

--replace functionality
vim.keymap.set('n', '<A-r>', function()
  local old = vim.fn.input('Replace: ')
  if old ~= '' then
    local new = vim.fn.input('With: ')
    vim.cmd(string.format('%%s/%s/%s/g', old, new))
  end
end, { desc = 'Replace text with k prefix' })
