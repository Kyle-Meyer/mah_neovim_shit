local plugins = {
  {
        'nvim-telescope/telescope.nvim',
        branch = '0.1.x',
        dependencies = { 'nvim-lua/plenary.nvim' }
  },
  {
    'nvim-telescope/telescope-fzf-native.nvim',
    build = 'make',
  },
    'nvim-telescope/telescope-project.nvim', -- Telescope Project, It's a Telescope extension to help you manage your projects
    "nvim-telescope/telescope-file-browser.nvim",
  {
    "nvim-neo-tree/neo-tree.nvim", -- A file explorer tree for neovim written in lua
    branch = "v2.x",
    dependencies = {
    "nvim-lua/plenary.nvim",
    "nvim-tree/nvim-web-devicons", -- not strictly required, but recommended
    "MunifTanjim/nui.nvim", -- Window management
    },
  },
  {
    "mfussenegger/nvim-lint",
  },
  {
    "jose-elias-alvarez/null-ls.nvim",
    event = "VeryLazy",
    opts = function()
      return require "custom.configs.null-ls"
    end,
  },
  {
    "neovim/nvim-lspconfig",
    config = function ()
      require "custom.configs.lspconfig"
    end,
  },
  {
    "williamboman/mason.nvim",
    opts = {
      ensure_installed = {
        "clangd",
        "clang-format",
        "codelldb",
      }
    }
  }
}
return plugins
