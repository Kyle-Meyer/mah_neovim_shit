print("Custom lspconfig.lua is loading!")

local lspconfig = require("lspconfig")

-- Get capabilities from cmp_nvim_lsp if available
local capabilities = vim.lsp.protocol.make_client_capabilities()
local has_cmp, cmp_nvim_lsp = pcall(require, "cmp_nvim_lsp")
if has_cmp then
  capabilities = cmp_nvim_lsp.default_capabilities()
end

local my_on_attach = function(client, bufnr)
  print("my_on_attach called for client: " .. client.name .. " on buffer: " .. bufnr)
  
  -- Function key LSP keybindings
  local function map(mode, lhs, rhs, desc)
    vim.keymap.set(mode, lhs, rhs, { 
      buffer = bufnr, 
      noremap = true, 
      silent = true, 
      desc = desc 
    })
  end
  
  -- Function key Navigation
  map("n", "<F1>", vim.lsp.buf.hover, "LSP: Hover documentation")
  map("n", "<F2>", vim.lsp.buf.definition, "LSP: Go to definition")
  map("n", "<F3>", vim.lsp.buf.references, "LSP: Go to references")
  map("n", "<F4>", vim.lsp.buf.implementation, "LSP: Go to implementation")
  map("n", "<F5>", vim.lsp.buf.declaration, "LSP: Go to declaration")
  
  -- Code actions
  map("n", "<F6>", vim.lsp.buf.code_action, "LSP: Code action")
  map("n", "<F7>", vim.lsp.buf.rename, "LSP: Rename symbol")
  
  -- Diagnostics
  map("n", "<F8>", vim.diagnostic.goto_prev, "LSP: Previous diagnostic")
  map("n", "<F9>", vim.diagnostic.goto_next, "LSP: Next diagnostic")
  map("n", "<F10>", vim.diagnostic.open_float, "LSP: Show diagnostic")
  
  -- Clangd-specific
  if client.name == "clangd" then
    map("n", "<F12>", "<cmd>ClangdSwitchSourceHeader<CR>", "LSP: Switch header/source")
  end
  
  -- Keep original keybindings as fallbacks
  map("n", "gd", vim.lsp.buf.definition, "LSP: Go to definition")
  map("n", "K", vim.lsp.buf.hover, "LSP: Hover documentation")
  map("n", "gr", vim.lsp.buf.references, "LSP: Go to references")
  map("n", "gi", vim.lsp.buf.implementation, "LSP: Go to implementation")
  
  print("Keymaps set for buffer: " .. bufnr)
end

-- Setup clangd
lspconfig.clangd.setup{
  on_attach = function(client, bufnr)
    print("Clangd on_attach wrapper called")
    client.server_capabilities.signatureHelpProvider = false
    my_on_attach(client, bufnr)
  end,
  capabilities = capabilities,
  cmd = {
    "clangd",
    "--background-index",
    "--clang-tidy",
    "--header-insertion=iwyu",
    "--completion-style=detailed",
  }
}

-- Setup gopls
lspconfig.gopls.setup({
  on_attach = my_on_attach,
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
