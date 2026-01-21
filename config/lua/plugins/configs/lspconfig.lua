local M = require("plugins.configs.lspconfig")  -- Get the base config
local capabilities = M.capabilities

local lspconfig = require("lspconfig")

print("Custom lspconfig.lua is loading!")

-- Define your custom on_attach that DOESN'T call base.on_attach
local my_on_attach = function(client, bufnr)
  print("my_on_attach called for client: " .. client.name .. " on buffer: " .. bufnr)
  
  -- Numpad LSP keybindings
  local function map(mode, lhs, rhs, desc)
    vim.keymap.set(mode, lhs, rhs, { 
      buffer = bufnr, 
      noremap = true, 
      silent = true, 
      desc = desc 
    })
  end
  
  -- Numpad Navigation
  map("n", "<kHome>", vim.lsp.buf.definition, "LSP: Go to definition")           -- Numpad 7
  map("n", "<kPageUp>", vim.lsp.buf.declaration, "LSP: Go to declaration")       -- Numpad 9
  map("n", "<kEnd>", vim.lsp.buf.implementation, "LSP: Go to implementation")    -- Numpad 1
  map("n", "<kPageDown>", vim.lsp.buf.references, "LSP: Go to references")       -- Numpad 3
  map("n", "<k5>", vim.lsp.buf.hover, "LSP: Hover documentation")                -- Numpad 5
  
  -- Numpad Code Actions
  map("n", "<k4>", vim.lsp.buf.code_action, "LSP: Code action")                  -- Numpad 4
  map("n", "<k6>", vim.lsp.buf.rename, "LSP: Rename symbol")                     -- Numpad 6
  
  -- Numpad Diagnostics
  map("n", "<k8>", vim.diagnostic.goto_prev, "LSP: Previous diagnostic")         -- Numpad 8
  map("n", "<k2>", vim.diagnostic.goto_next, "LSP: Next diagnostic")             -- Numpad 2
  map("n", "<k0>", vim.diagnostic.open_float, "LSP: Show diagnostic")            -- Numpad 0
  
  -- Clangd-specific
  if client.name == "clangd" then
    map("n", "<kPlus>", "<cmd>ClangdSwitchSourceHeader<CR>", "LSP: Switch header/source")
  end
  
  print("Keymaps set for buffer: " .. bufnr)
end

-- Setup clangd with your custom on_attach
lspconfig.clangd.setup{
  on_attach = function(client, bufnr)
    print("Clangd on_attach wrapper called")
    client.server_capabilities.signatureHelpProvider = false
    my_on_attach(client, bufnr)
  end,
  on_init = M.on_init,
  capabilities = capabilities,
  cmd = {
    "clangd",
    "--background-index",
    "--clang-tidy",
    "--header-insertion=iwyu",
    "--completion-style=detailed",
  }
}

-- Setup gopls with base on_attach (or your custom one if you want)
lspconfig.gopls.setup({
  on_attach = M.on_attach,  -- Use base on_attach for gopls
  on_init = M.on_init,
  capabilities = capabilities,
  settings = { 
    gopls = { 
      analyses = { 
        unusedparams = true,
      },  
      staticcheck = true,
      gofumpt = true,
    },  
  },  
})
