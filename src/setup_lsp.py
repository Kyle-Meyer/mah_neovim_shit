#!/usr/bin/env python3
import os
import subprocess
import shutil

def setup_clangd_lsp(container_name, neovim_config_dir="/root/.config/nvim", project_root_dir="/workdir"):
    """
    Set up clangd LSP for C/C++ autocompletion in a RHEL 8 container.
    
    Args:
        container_name (str): Name of the running container
        neovim_config_dir (str): Path to Neovim configuration directory inside the container
        project_root_dir (str): Path to the project root directory inside the container
    """
    print("Setting up clangd LSP in container...")
    
    # Step 1: Install clangd
    print("Installing clangd and related packages...")
    subprocess.run([
        "podman", "exec", container_name,
        "dnf", "install", "-y", "clang-tools-extra", "llvm", "xclip"
    ], check=True)
    
    # Step 2: Configure Neovim's LSP settings for clangd
    print("Configuring Neovim to use clangd...")
    
    # Create lsp directory structure in container
    subprocess.run([
        "podman", "exec", container_name,
        "mkdir", "-p", f"{neovim_config_dir}/lua/lsp"
    ], check=True)
    
    # Create temporary clangd.lua file
    temp_clangd_lua = "/tmp/clangd.lua"
    with open(temp_clangd_lua, 'w') as f:
        f.write('''
local lspconfig = require('lspconfig')

lspconfig.clangd.setup{
  cmd = {
    "clangd",
    "--background-index",
    "--clang-tidy",
    "--header-insertion=iwyu",
    "--completion-style=detailed",
    "--function-arg-placeholders",
    "--fallback-style=llvm"
  },
  filetypes = { "c", "cpp", "objc", "objcpp", "cuda", "proto" },
  -- Use project root directory
  root_dir = function()
    return vim.loop.cwd()
  end,
}
''')
    
    # Copy clangd.lua to container
    subprocess.run([
        "podman", "cp", 
        temp_clangd_lua, 
        f"{container_name}:{neovim_config_dir}/lua/lsp/clangd.lua"
    ], check=True)
    
    # Remove temporary file
    os.remove(temp_clangd_lua)
    
    # Update init.lua to load clangd LSP config if needed
    # First, check if init.lua exists
    result = subprocess.run([
        "podman", "exec", container_name,
        "test", "-f", f"{neovim_config_dir}/init.lua"
    ], check=False)
    
    if result.returncode == 0:
        # Use a here-document approach which is more reliable
        subprocess.run([
            "podman", "exec", container_name,
            "bash", "-c", f"""
            if ! grep -q 'require("lsp.clangd")' {neovim_config_dir}/init.lua; then
                cat >> {neovim_config_dir}/init.lua << 'EOF'

-- Load clangd LSP configuration
require("lsp.clangd")
EOF
            fi
            """
        ], check=True)
    
    # Step 3: Generate compile_commands.json if not present
    # Check if compile_commands.json exists in project root
    result = subprocess.run([
        "podman", "exec", container_name,
        "test", "-f", f"{project_root_dir}/compile_commands.json"
    ], check=False)
    
    if result.returncode != 0:
        print("No compile_commands.json found, attempting to generate one...")
        
        # Check for conanfile.py or conanfile.txt (Conan 2 project)
        conanfile_py_result = subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", f"{project_root_dir}/conanfile.py"
        ], check=False)
        
        conanfile_txt_result = subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", f"{project_root_dir}/conanfile.txt"
        ], check=False)
        
        if conanfile_py_result.returncode == 0 or conanfile_txt_result.returncode == 0:
            print("Conan project detected, generating compile_commands.json using existing Conan setup...")
            
            try:
                # Set environment variable and install dependencies
                print("Setting CONAN_CMAKE_EXPORT_COMPILE_COMMANDS and installing dependencies...")
                subprocess.run([
                    "podman", "exec", "-w", project_root_dir, container_name,
                    "bash", "-c", "export CONAN_CMAKE_EXPORT_COMPILE_COMMANDS=ON && conan install . --build=missing -o\"dev_mode=True\" "
                ], check=True)
                
                # Try conan-release preset first, then fallback to conan-default
                print("Running CMake with Conan preset...")
                cmake_success = False
                
                # Try conan-release preset first
                try:
                    subprocess.run([
                        "podman", "exec", "-w", project_root_dir, container_name,
                        "cmake", "--preset", "conan-release", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"
                    ], check=True)
                    cmake_success = True
                    print("Successfully ran CMake with conan-release preset")
                except subprocess.CalledProcessError:
                    print("conan-release preset failed, trying conan-default...")
                    
                # Fallback to conan-default if conan-release failed
                if not cmake_success:
                    try:
                        subprocess.run([
                            "podman", "exec", "-w", project_root_dir, container_name,
                            "cmake", "--preset", "conan-default", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON"
                        ], check=True)
                        cmake_success = True
                        print("Successfully ran CMake with conan-default preset")
                    except subprocess.CalledProcessError:
                        print("conan-default preset also failed")
                
                if cmake_success:
                    # Link the compile_commands.json file
                    print("Linking compile_commands.json to project root...")
                    subprocess.run([
                        "podman", "exec", "-w", project_root_dir, container_name,
                        "bash", "-c", "ln -sf $(find build -name 'compile_commands.json' | head -1) ./compile_commands.json"
                    ], check=True)
                    
                    print("Successfully generated compile_commands.json using Conan presets")
                else:
                    raise subprocess.CalledProcessError(1, "cmake")
                    
            except subprocess.CalledProcessError as e:
                print(f"WARNING: Failed to generate compile_commands.json with Conan: {e}")
                print("Creating empty compile_commands.json - LSP will have limited functionality")
                
                # Create a basic compile_commands.json for clangd to work with basic functionality
                temp_compile_commands = "/tmp/compile_commands.json"
                with open(temp_compile_commands, 'w') as f:
                    f.write('[]')
                
                subprocess.run([
                    "podman", "cp",
                    temp_compile_commands,
                    f"{container_name}:{project_root_dir}/compile_commands.json"
                ], check=True)
                
                os.remove(temp_compile_commands)
                print("Created empty compile_commands.json - LSP will have limited functionality")
        
        # Check for CMakeLists.txt (standard CMake project without Conan)
        elif subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", f"{project_root_dir}/CMakeLists.txt"
        ], check=False).returncode == 0:
            print("Standard CMake project detected, generating compile_commands.json...")
            # Create build directory
            subprocess.run([
                "podman", "exec", container_name,
                "mkdir", "-p", f"{project_root_dir}/build"
            ], check=True)
            
            # Run CMake with export compile commands
            try:
                subprocess.run([
                    "podman", "exec", "-w", project_root_dir, container_name,
                    "cmake", "-DCMAKE_EXPORT_COMPILE_COMMANDS=ON", "-DCMAKE_TOOLCHAIN_FILE=dev_toolchain.cmake", "-B", "build", "-S", "."
                ], check=True)
                # Try a partial build to generate compile commands (with timeout)
                print("Attempting partial build to generate compile commands...")
                subprocess.run([
                    "podman", "exec", "-w", project_root_dir, container_name,
                    "cmake", "--build", "build", "--parallel", "2"
                ], check=False)  # Don't fail if build doesn't complete

                # Copy compile_commands.json to project root
                print("Linking compile_commands.json to project root...")
                find_result = subprocess.run([
                    "podman", "exec", "-w", project_root_dir, container_name,
                    "bash", "-c", "ln -sf $(find . -name 'compile_commands.json' | head -1) ./compile_commands.json"
                ], check=True)
                print("yup: ", find_result)
                print("Successfully generated compile_commands.json using CMake")
            except subprocess.CalledProcessError:
                print("WARNING: Failed to generate compile_commands.json with CMake")
        
        # Check for Makefile
        elif subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", f"{project_root_dir}/Makefile"
        ], check=False).returncode == 0:
            print("Make project detected, installing and using Bear to generate compile_commands.json...")
            # Install Bear
            try:
                subprocess.run([
                    "podman", "exec", container_name,
                    "dnf", "install", "-y", "bear"
                ], check=True)
                
                # Run Bear
                subprocess.run([
                    "podman", "exec", "-w", project_root_dir, container_name,
                    "bear", "--", "make"
                ], check=True)
                
                print("Successfully generated compile_commands.json using Bear")
            except subprocess.CalledProcessError:
                print("WARNING: Failed to generate compile_commands.json with Bear")
        
        else:
            print("WARNING: Could not detect build system to generate compile_commands.json")
            print("You may need to generate compile_commands.json manually for clangd to work properly")
            
            # Create a simple placeholder compile_commands.json
            temp_compile_commands = "/tmp/compile_commands.json"
            with open(temp_compile_commands, 'w') as f:
                f.write('[]')
            
            # Copy to container
            subprocess.run([
                "podman", "cp",
                temp_compile_commands,
                f"{container_name}:{project_root_dir}/compile_commands.json"
            ], check=True)
            
            # Remove temporary file
            os.remove(temp_compile_commands)
    
    # Step 4: Create .clangd configuration file
    temp_clangd_config = "/tmp/.clangd"
    with open(temp_clangd_config, 'w') as f:
        f.write('''CompileFlags:
  Add: [-Wall, -Wextra, -std=c++17]
  
Diagnostics:
  UnusedIncludes: Strict
  
InlayHints:
  Enabled: Yes
  ParameterNames: Yes
  DeducedTypes: Yes

Index:
  Background: Build
''')
    
    # Copy .clangd to container
    subprocess.run([
        "podman", "cp",
        temp_clangd_config,
        f"{container_name}:{project_root_dir}/.clangd"
    ], check=True)
    
    # Remove temporary file
    os.remove(temp_clangd_config)
    
    print("clangd LSP setup complete!")
    return True

def verify_lsp_setup(container_name, neovim_config_dir="/root/.config/nvim", project_root_dir="/workdir"):
    """Verify that clangd LSP is properly set up in the container."""
    print("Verifying clangd LSP setup...")
    
    # Check if clangd is installed
    print("Checking clangd installation...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "which", "clangd"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode != 0:
        print("ERROR: clangd is not installed or not in PATH!")
        return False
    else:
        print(f"clangd found at: {result.stdout.strip()}")
    
    # Check clangd version
    result = subprocess.run([
        "podman", "exec", container_name,
        "clangd", "--version"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        print(f"clangd version: {result.stdout.strip()}")
    else:
        print("WARNING: Could not get clangd version")
    
    # Check if compile_commands.json exists
    result = subprocess.run([
        "podman", "exec", container_name,
        "test", "-f", f"{project_root_dir}/compile_commands.json"
    ], check=False)
    
    if result.returncode == 0:
        print("compile_commands.json found.")
    else:
        print("WARNING: compile_commands.json not found! LSP functionality may be limited.")
    
    # Check Neovim LSP configuration
    result = subprocess.run([
        "podman", "exec", container_name,
        "test", "-f", f"{neovim_config_dir}/lua/lsp/clangd.lua"
    ], check=False)
    
    if result.returncode == 0:
        print("Neovim LSP configuration found.")
    else:
        print("WARNING: Neovim LSP configuration not found!")
    
    # Check if the clangd configuration is required in init.lua
    result = subprocess.run([
        "podman", "exec", container_name,
        "grep", "-q", "require(\"lsp.clangd\")", f"{neovim_config_dir}/init.lua"
    ], check=False)
    
    if result.returncode == 0:
        print("LSP configuration is properly required in init.lua")
    else:
        print("WARNING: LSP configuration is not required in init.lua!")
    
    print("\nLSP verification completed. Start Neovim and check :LspInfo for final confirmation.")
    print("To test if the LSP is working, open a C/C++ file and try:")
    print("  - Hover over a symbol (K): should show type information")
    print("  - Goto definition (gd): should jump to definition")
    print("  - Code completion: should show suggestions as you type")
    
    return True
