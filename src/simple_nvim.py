import os
import subprocess
import yaml
import argparse
import sys
import tempfile

def get_service_name_from_compose(compose_file):
    """Extract the main service name from compose.yaml."""
    with open(compose_file, 'r') as f:
        compose_data = yaml.safe_load(f)
    
    services = compose_data.get('services', {})
    
    # Look for common service names
    for preferred_name in ['dev', 'app', 'main']:
        if preferred_name in services:
            return preferred_name
    
    # Return the first service if no preferred name found
    if services:
        return list(services.keys())[0]
    
    return None

def build_dev_image_if_needed(compose_file, service_name):
    """Build the dev image if it doesn't exist and service uses build context."""
    with open(compose_file, 'r') as f:
        compose_data = yaml.safe_load(f)
    
    service = compose_data.get('services', {}).get(service_name, {})
    
    # If service uses image directly, no need to build
    if 'image' in service:
        return service['image']
    
    # If service uses build, we need to ensure the image exists
    if 'build' not in service:
        print(f"Service {service_name} has no image or build configuration")
        return None
    
    # Generate expected image name
    project_name = os.path.basename(os.path.dirname(compose_file))
    build_config = service['build']
    
    if isinstance(build_config, dict):
        target = build_config.get('target', '')
        if target:
            expected_image = f"{project_name}_{service_name}_{target.lower()}"
        else:
            expected_image = f"{project_name}_{service_name}"
    else:
        expected_image = f"{project_name}_{service_name}"
    
    # Check if image already exists
    result = subprocess.run([
        "podman", "images", "--format", "{{.Repository}}", expected_image
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
    if result.returncode == 0 and expected_image in result.stdout.decode():
        print(f"✓ Image {expected_image} already exists")
        return expected_image
    
    # Try to build the image using podman-compose
    print(f"Building image {expected_image} using podman-compose...")
    
    try:
        result = subprocess.run([
            "podman-compose", "-f", compose_file, "build", service_name
        ], cwd=os.path.dirname(compose_file), check=True, 
           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        print(f"✓ Successfully built {expected_image}")
        return expected_image
        
    except subprocess.CalledProcessError as e:
        print(f"Failed to build image: {e}")
        
        # Try to find any existing image that might match
        result = subprocess.run([
            "podman", "images", "--format", "{{.Repository}}", 
            f"localhost/{project_name}*"
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        if result.returncode == 0 and result.stdout.decode().strip():
            images = result.stdout.decode().strip().split('\n')
            for img in images:
                if service_name in img or 'dev' in img:
                    print(f"Using existing image: {img}")
                    return img
        
        return None

def extract_appimage(appimage_path, extract_dir):
    """Extract the Neovim AppImage."""
    print(f"Extracting Neovim AppImage to {extract_dir}...")
    
    os.makedirs(extract_dir, exist_ok=True)
    
    # Check if already extracted
    squashfs_dir = os.path.join(extract_dir, "squashfs-root")
    if os.path.exists(squashfs_dir):
        print("AppImage already extracted")
        return squashfs_dir
    
    try:
        # Python 3.6 compatible subprocess call
        result = subprocess.run([
            appimage_path, "--appimage-extract"
        ], cwd=extract_dir, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        print("AppImage extracted successfully")
        return squashfs_dir
        
    except subprocess.CalledProcessError as e:
        print(f"Failed to extract AppImage: {e}")
        return None

def generate_compile_commands(project_dir, output_file):
    """Generate compile_commands.json using Conan + CMake in a temporary container."""
    print("Generating compile_commands.json...")
    
    # Get base image from the project's compose file
    compose_file = os.path.join(project_dir, 'compose.yaml')
    if not os.path.exists(compose_file):
        print(f"No compose.yaml found in {project_dir}")
        return False
    
    service_name = get_service_name_from_compose(compose_file)
    if not service_name:
        print("Could not determine service name from compose.yaml")
        return False
    
    # Build or get the base image
    base_image = build_dev_image_if_needed(compose_file, service_name)
    if not base_image:
        print("Could not determine or build base image from compose.yaml")
        return False
    
    print(f"Using base image: {base_image}")
    
    # Create temporary container for building
    temp_container = f"temp_compile_commands_{os.path.basename(project_dir)}"
    
    try:
        # Remove any existing temp container
        subprocess.run(["podman", "rm", "-f", temp_container], 
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        # Create and start container with project mounted
        print("Creating temporary container for compile_commands generation...")
        subprocess.run([
            "podman", "run", "-d", "--name", temp_container,
            "-v", f"{project_dir}:/workspace:rw",
            "-w", "/workspace",
            base_image,
            "sleep", "300"
        ], check=True)
        
        # Generate compile_commands.json inside container
        print("Running Conan install...")
        
        # Set up Conan profile
        subprocess.run([
            "podman", "exec", temp_container,
            "bash", "-c", "conan profile detect --force 2>/dev/null || true"
        ])
        
        # Install dependencies with compile commands export
        print("Running Conan install with compile commands export...")
        conan_result = subprocess.run([
            "podman", "exec", temp_container,
            "bash", "-c", """
            export CONAN_CMAKE_EXPORT_COMPILE_COMMANDS=ON
            conan install . --build=missing -s build_type=Release -o "&:dev_mode=True"
            """
        ], capture_output=True, text=True)
        
        if conan_result.returncode != 0:
            print(f"Conan install failed: {conan_result.stderr}")
            return False
        
        print("✓ Conan install completed")
        
        # Debug: Show what files exist before CMake
        print("Files before CMake configuration:")
        subprocess.run([
            "podman", "exec", temp_container,
            "find", "/workspace", "-name", "*.json", "-o", "-name", "CMakePresets.json", "-o", "-name", "build"
        ], capture_output=False)
        
        # Try different CMake strategies with proper compile commands handling
        print("Configuring with CMake...")
        
        # Strategy 1: Try the conan-release preset (since we're using Release build)
        cmake_strategies = [
            ("conan-release preset", "cmake --preset conan-release -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"),
            ("conan-default preset", "cmake --preset conan-default -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"),
        ]
        
        cmake_success = False
        build_dir = None
        
        for strategy_name, command in cmake_strategies:
            print(f"  Trying {strategy_name}...")
            result = subprocess.run([
                "podman", "exec", temp_container,
                "bash", "-c", command + " && pwd && ls -la"
            ], capture_output=True, text=True)
            
            if result.returncode == 0:
                print(f"  ✓ {strategy_name} succeeded")
                print(f"  Output: {result.stdout}")
                cmake_success = True
                
                # Try to determine build directory from preset
                if "conan-release" in strategy_name:
                    build_dir = "/workspace/build/Release"
                elif "conan-default" in strategy_name:
                    build_dir = "/workspace/build"
                break
            else:
                print(f"  ✗ {strategy_name} failed: {result.stderr}")
        
        # Strategy 2: Manual CMake configuration if presets fail
        if not cmake_success:
            print("  Trying manual CMake configuration...")
            
            # Find the conan toolchain
            toolchain_result = subprocess.run([
                "podman", "exec", temp_container,
                "find", "/workspace", "-name", "conan_toolchain.cmake", "-type", "f"
            ], capture_output=True, text=True)
            
            if toolchain_result.stdout.strip():
                toolchain_path = toolchain_result.stdout.strip().split('\n')[0]
                print(f"  Found toolchain: {toolchain_path}")
                
                # Use the found toolchain
                result = subprocess.run([
                    "podman", "exec", temp_container,
                    "bash", "-c", f"""
                    mkdir -p build_manual
                    cmake -B build_manual -S . \
                        -DCMAKE_TOOLCHAIN_FILE={toolchain_path} \
                        -DCMAKE_BUILD_TYPE=Release \
                        -DCMAKE_EXPORT_COMPILE_COMMANDS=ON && \
                    ls -la build_manual/
                    """
                ], capture_output=True, text=True)
                
                if result.returncode == 0:
                    print("  ✓ Manual CMake configuration succeeded")
                    print(f"  Output: {result.stdout}")
                    cmake_success = True
                    build_dir = "/workspace/build_manual"
                else:
                    print(f"  ✗ Manual CMake configuration failed: {result.stderr}")
        
        if not cmake_success:
            print("All CMake strategies failed")
            return False
        
        # Debug: Show directory structure after CMake
        print("Directory structure after CMake:")
        subprocess.run([
            "podman", "exec", temp_container,
            "bash", "-c", "find /workspace -type f -name '*.json' | head -20"
        ], capture_output=False)
        
        # Strategy 3: Run partial build to ensure compile_commands.json is complete
        print("Running partial build to ensure compile_commands.json is complete...")
        build_result = subprocess.run([
            "podman", "exec", temp_container,
            "bash", "-c", f"""
            cd /workspace
            if [ -d "build/Release" ]; then
                echo "Building in build/Release"
                cmake --build build/Release --parallel 2 || echo "Build failed, continuing..."
                ls -la build/Release/compile_commands.json 2>/dev/null || echo "No compile_commands.json in build/Release"
            elif [ -d "build_manual" ]; then
                echo "Building in build_manual"
                cmake --build build_manual --parallel 2 || echo "Build failed, continuing..."
                ls -la build_manual/compile_commands.json 2>/dev/null || echo "No compile_commands.json in build_manual"
            elif [ -d "build" ]; then
                echo "Building in build"
                cmake --build build --parallel 2 || echo "Build failed, continuing..."
                ls -la build/compile_commands.json 2>/dev/null || echo "No compile_commands.json in build"
            fi
            """
        ], capture_output=True, text=True)
        
        print(f"Build output: {build_result.stdout}")
        if build_result.stderr:
            print(f"Build stderr: {build_result.stderr}")
        
        # Find and copy compile_commands.json with more thorough search
        print("Looking for compile_commands.json...")
        find_result = subprocess.run([
            "podman", "exec", temp_container,
            "bash", "-c", """
            echo "=== Searching for compile_commands.json ==="
            find /workspace -name "compile_commands.json" -type f -exec ls -la {} \; 2>/dev/null || echo "No compile_commands.json found"
            echo "=== Searching for any JSON files ==="
            find /workspace -name "*.json" -type f | grep -i compile || echo "No compile-related JSON files found"
            echo "=== Directory contents ==="
            ls -la /workspace/
            if [ -d "/workspace/build" ]; then
                echo "=== build directory ==="
                ls -la /workspace/build/
            fi
            if [ -d "/workspace/build/Release" ]; then
                echo "=== build/Release directory ==="
                ls -la /workspace/build/Release/
            fi
            if [ -d "/workspace/build_manual" ]; then
                echo "=== build_manual directory ==="
                ls -la /workspace/build_manual/
            fi
            """
        ], capture_output=True, text=True)
        
        print("Search results:")
        print(find_result.stdout)
        
        # Extract compile_commands.json file paths from the output
        compile_commands_files = []
        for line in find_result.stdout.split('\n'):
            if 'compile_commands.json' in line and '/workspace/' in line:
                # Extract the file path
                if line.startswith('/workspace/'):
                    compile_commands_files.append(line.strip())
                elif '->' in line:  # ls -la output
                    parts = line.split()
                    if len(parts) > 8:
                        path = ' '.join(parts[8:])
                        if path.startswith('/workspace/'):
                            compile_commands_files.append(path)
        
        if not compile_commands_files:
            print("❌ compile_commands.json not found after CMake configuration")
            
            # Try a manual approach - sometimes the file is created but not where expected
            print("Attempting manual CMake with explicit compile commands generation...")
            manual_result = subprocess.run([
                "podman", "exec", temp_container,
                "bash", "-c", """
                cd /workspace
                rm -rf manual_build
                mkdir -p manual_build
                cd manual_build
                cmake .. -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_BUILD_TYPE=Release
                ls -la compile_commands.json 2>/dev/null || echo "Still no compile_commands.json"
                pwd
                find . -name "*.json" -type f
                """
            ], capture_output=True, text=True)
            
            print(f"Manual attempt output: {manual_result.stdout}")
            
            # Try once more to find it
            final_search = subprocess.run([
                "podman", "exec", temp_container,
                "find", "/workspace", "-name", "compile_commands.json", "-type", "f"
            ], capture_output=True, text=True)
            
            if final_search.stdout.strip():
                compile_commands_files = [f.strip() for f in final_search.stdout.strip().split('\n') if f.strip()]
            
            if not compile_commands_files:
                return False
        
        # Choose the best compile_commands.json (prefer one in build directory)
        best_file = None
        for file in compile_commands_files:
            if file:
                print(f"Found: {file}")
                if 'build' in file.lower():
                    best_file = file
                    break
        
        if not best_file:
            best_file = compile_commands_files[0]
        
        print(f"Using: {best_file}")
        
        # Check file size to make sure it's not empty
        size_result = subprocess.run([
            "podman", "exec", temp_container,
            "wc", "-l", best_file
        ], capture_output=True, text=True)
        
        if size_result.returncode == 0:
            lines = size_result.stdout.strip().split()[0]
            print(f"File contains {lines} lines")
            
            if int(lines) < 5:
                print("Warning: compile_commands.json seems very small")
                # Show content for debugging
                subprocess.run([
                    "podman", "exec", temp_container,
                    "head", "-20", best_file
                ], capture_output=False)
        
        # Copy to host
        subprocess.run([
            "podman", "cp", 
            f"{temp_container}:{best_file}",
            output_file
        ], check=True)
        
        print(f"✅ compile_commands.json saved to: {output_file}")
        
        # Also create a symlink in the project directory for convenience
        project_link = os.path.join(project_dir, "compile_commands.json")
        if os.path.exists(project_link) or os.path.islink(project_link):
            os.remove(project_link)
        
        try:
            os.symlink(output_file, project_link)
            print(f"✅ Created symlink: {project_link} -> {output_file}")
        except OSError as e:
            print(f"Could not create symlink: {e}")
        
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"Failed to generate compile_commands.json: {e}")
        return False
    finally:
        # Clean up temp container
        subprocess.run(["podman", "rm", "-f", temp_container], 
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def create_nvim_container(project_dir, nvim_container_name, base_image, 
                         nvim_extracted_dir, nvchad_config_dir, compile_commands_file):
    """Create and configure the Neovim container."""
    print(f"Creating Neovim container: {nvim_container_name}")
    
    # Remove existing container if it exists
    subprocess.run(["podman", "rm", "-f", nvim_container_name], 
                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
    # Prepare volume mounts
    volumes = [
        f"{project_dir}:/workspace:rw",
        f"{nvim_extracted_dir}:/opt/nvim:ro",
        f"{nvchad_config_dir}:/root/.config/nvim:rw",
    ]
    
    # Add compile_commands.json if it exists
    if os.path.exists(compile_commands_file):
        volumes.append(f"{compile_commands_file}:/workspace/compile_commands.json:ro")
        print(f"✓ Mounting compile_commands.json from: {compile_commands_file}")
    else:
        print(f"⚠️  compile_commands.json not found at: {compile_commands_file}")
    
    # Add Neovim data directories
    nvim_data_dirs = [
        ("~/.local/share/nvim", "/root/.local/share/nvim"),
        ("~/.local/state/nvim", "/root/.local/state/nvim"), 
        ("~/.cache/nvim", "/root/.cache/nvim"),
    ]
    
    for host_dir, container_dir in nvim_data_dirs:
        expanded_host_dir = os.path.expanduser(host_dir)
        os.makedirs(expanded_host_dir, exist_ok=True)
        volumes.append(f"{expanded_host_dir}:{container_dir}:rw")
    
    # Build podman run command
    cmd = [
        "podman", "run", "-d", "--name", nvim_container_name,
        "-w", "/workspace",
        "--network", "host"
    ]
    
    # Add all volume mounts
    for volume in volumes:
        cmd.extend(["-v", volume])
    
    # Add the base image and keep container running
    cmd.extend([base_image, "sleep", "infinity"])
    
    try:
        subprocess.run(cmd, check=True)
        print(f"✅ Container {nvim_container_name} created successfully")
        
        # Set up nvim executable
        setup_nvim_executable(nvim_container_name)
        
        # Set up basic LSP if clangd is available
        setup_basic_lsp(nvim_container_name)
        
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"Failed to create container: {e}")
        return False

def setup_nvim_executable(container_name):
    """Set up the nvim executable in the container."""
    print("Setting up nvim executable...")
    
    nvim_script = '''#!/bin/bash
exec /opt/nvim/AppRun "$@"
'''
    
    # Create the wrapper script
    subprocess.run([
        "podman", "exec", container_name,
        "bash", "-c", f"echo '{nvim_script}' > /usr/local/bin/nvim && chmod +x /usr/local/bin/nvim"
    ], check=True)
    
    # Test nvim
    result = subprocess.run([
        "podman", "exec", container_name,
        "nvim", "--version"
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    
    if result.returncode == 0:
        print("✅ nvim executable ready")
        return True
    else:
        print(f"⚠️  nvim test failed: {result.stderr}")
        return False

def setup_basic_lsp(container_name):
    """Set up basic LSP configuration and install clangd if needed."""
    print("Setting up LSP configuration...")
    
    # Check if clangd is available, install if not
    result = subprocess.run([
        "podman", "exec", container_name,
        "which", "clangd"
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    
    if result.returncode != 0:
        print("clangd not found, installing...")
        
        # Install clang-tools-extra (contains clangd)
        try:
            install_result = subprocess.run([
                "podman", "exec", container_name,
                "dnf", "install", "-y", "clang-tools-extra"
            ], capture_output=True, text=True)
            
            if install_result.returncode == 0:
                print("✅ clangd installed successfully")
                
                # Verify installation
                verify_result = subprocess.run([
                    "podman", "exec", container_name,
                    "clangd", "--version"
                ], capture_output=True, text=True)
                
                if verify_result.returncode == 0:
                    version_line = verify_result.stdout.split('\n')[0]
                    print(f"✅ clangd version: {version_line}")
                else:
                    print("⚠️  clangd installation verification failed")
                    return False
            else:
                print(f"⚠️  Failed to install clangd: {install_result.stderr}")
                return False
                
        except subprocess.CalledProcessError as e:
            print(f"⚠️  Error installing clangd: {e}")
            return False
    else:
        print("✅ clangd already available")
    
    # Create basic clangd LSP config
    lsp_config = '''
-- Simple clangd LSP setup
local lspconfig = require('lspconfig')

lspconfig.clangd.setup{
  cmd = { "clangd", "--background-index", "--clang-tidy", "--completion-style=detailed" },
  filetypes = { "c", "cpp", "objc", "objcpp" },
  root_dir = function()
    return vim.loop.cwd()
  end,
}
'''
    
    # Create LSP directory and config
    subprocess.run([
        "podman", "exec", container_name,
        "mkdir", "-p", "/root/.config/nvim/lua/lsp"
    ], check=True)
    
    # Write LSP config
    with tempfile.NamedTemporaryFile(mode='w', suffix='.lua', delete=False) as f:
        f.write(lsp_config)
        temp_file = f.name
    
    try:
        subprocess.run([
            "podman", "cp", temp_file,
            f"{container_name}:/root/.config/nvim/lua/lsp/clangd.lua"
        ], check=True)
        
        # Add to init.lua if it exists
        result = subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", "/root/.config/nvim/init.lua"
        ])
        
        if result.returncode == 0:
            subprocess.run([
                "podman", "exec", container_name,
                "bash", "-c", '''
                if ! grep -q "require.*lsp.clangd" /root/.config/nvim/init.lua; then
                    echo 'require("lsp.clangd")' >> /root/.config/nvim/init.lua
                fi
                '''
            ], check=True)
        
        print("✅ LSP configuration ready")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"Failed to setup LSP: {e}")
        return False
    finally:
        os.unlink(temp_file)

def main():
    parser = argparse.ArgumentParser(description="Simple Neovim Container Manager")
    parser.add_argument("project_dir", nargs='?', default=os.getcwd(), 
                       help="Project directory (default: current directory)")
    parser.add_argument("--appimage", 
                       default="/storage/kyle.meyer/neovim_for_container_stuff/neovim-lsp/resources/nvim.appimage",
                       help="Path to Neovim AppImage")
    parser.add_argument("--extract-dir", 
                       default="/storage/kyle.meyer/neovim_for_container_stuff/extracted",
                       help="Directory to extract AppImage")
    parser.add_argument("--nvchad-config", 
                       default="~/.config/nvim",
                       help="Path to NvChad config directory")
    parser.add_argument("--compile-commands-dir",
                       default="~/.cache/nvim-lsp",
                       help="Directory to store compile_commands.json files")
    parser.add_argument("--generate-compile-commands", action="store_true",
                       help="Generate new compile_commands.json")
    parser.add_argument("--container-name",
                       help="Override container name (default: <project>_nvim)")
    
    args = parser.parse_args()
    
    # Expand paths
    project_dir = os.path.abspath(args.project_dir)
    nvchad_config_dir = os.path.expanduser(args.nvchad_config)
    compile_commands_dir = os.path.expanduser(args.compile_commands_dir)
    
    # Validate inputs
    if not os.path.exists(project_dir):
        print(f"Project directory not found: {project_dir}")
        return 1
    
    if not os.path.exists(args.appimage):
        print(f"AppImage not found: {args.appimage}")
        return 1
    
    if not os.path.exists(nvchad_config_dir):
        print(f"NvChad config not found: {nvchad_config_dir}")
        return 1
    
    # Get project info
    project_name = os.path.basename(project_dir)
    container_name = args.container_name or f"{project_name}_nvim"
    
    compose_file = os.path.join(project_dir, 'compose.yaml')
    if not os.path.exists(compose_file):
        print(f"No compose.yaml found in {project_dir}")
        return 1
    
    service_name = get_service_name_from_compose(compose_file)
    
    # Build or get the base image
    base_image = build_dev_image_if_needed(compose_file, service_name)
    
    if not base_image:
        print("Could not determine or build base image from compose.yaml")
        return 1
    
    print(f"Project: {project_name}")
    print(f"Container: {container_name}")
    print(f"Base image: {base_image}")
    print(f"Service: {service_name}")
    
    # Extract AppImage
    nvim_extracted_dir = extract_appimage(args.appimage, args.extract_dir)
    if not nvim_extracted_dir:
        return 1
    
    # Set up compile_commands.json
    os.makedirs(compile_commands_dir, exist_ok=True)
    compile_commands_file = os.path.join(compile_commands_dir, f"{project_name}_compile_commands.json")
    
    if args.generate_compile_commands or not os.path.exists(compile_commands_file):
        print(f"Generating compile_commands.json for {project_name}...")
        if not generate_compile_commands(project_dir, compile_commands_file):
            print("Failed to generate compile_commands.json, continuing without it...")
    else:
        print(f"Using existing compile_commands.json: {compile_commands_file}")
    
    # Create Neovim container
    if not create_nvim_container(project_dir, container_name, base_image,
                                nvim_extracted_dir, nvchad_config_dir, compile_commands_file):
        return 1
    
    print(f"\n🎉 Neovim container ready!")
    print(f"To use: podman exec -it {container_name} nvim")
    print(f"To update compile_commands.json: {sys.argv[0]} {project_dir} --generate-compile-commands")
    print(f"To stop: podman stop {container_name}")
    print(f"To remove: podman rm {container_name}")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
