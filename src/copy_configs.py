#!/usr/bin/env python3
"""
Setup script to deploy nvim configuration to the appropriate location.
"""

import os
import shutil
import sys
from pathlib import Path


def setup_nvim_config():
    """Copy nvim configuration to ~/.config/nvim"""
    
    # Get the script directory and project root
    script_dir = Path(__file__).parent
    project_root = script_dir.parent
    
    # Source and destination paths
    config_source = project_root / "config"
    nvim_config_dest = Path.home() / ".config" / "nvim"
    
    # Check if source exists
    if not config_source.exists():
        print(f"❌ Error: Config source not found at {config_source}")
        sys.exit(1)
    
    # Backup existing config if it exists
    if nvim_config_dest.exists():
        backup_path = Path.home() / ".config" / "nvim.backup"
        
        # Handle existing backup
        if backup_path.exists():
            response = input(f"⚠️  Backup already exists at {backup_path}. Overwrite? [y/N]: ")
            if response.lower() != 'y':
                print("Aborting setup.")
                sys.exit(1)
            shutil.rmtree(backup_path)
        
        print(f"📦 Backing up existing config to {backup_path}")
        shutil.move(str(nvim_config_dest), str(backup_path))
    
    # Create .config directory if it doesn't exist
    nvim_config_dest.parent.mkdir(parents=True, exist_ok=True)
    
    # Copy configuration
    print(f"📋 Copying nvim config from {config_source} to {nvim_config_dest}")
    shutil.copytree(config_source, nvim_config_dest)
    
    print("✅ Nvim configuration installed successfully!")
    print(f"   Location: {nvim_config_dest}")
    print("\n💡 Next steps:")
    print("   1. Open nvim - plugins will be installed automatically")
    print("   2. Run :checkhealth to verify installation")


def main():
    """Main entry point"""
    print("🚀 Setting up Neovim configuration...\n")
    
    try:
        setup_nvim_config()
    except Exception as e:
        print(f"❌ Error during setup: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
