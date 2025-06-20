#!/usr/bin/env python3
import os
import subprocess
import shutil
import yaml
import hashlib
import tempfile

def get_project_root():
    """Get the project root directory (where compose.yaml is located)."""
    current_dir = os.getcwd()
    while current_dir != '/':
        if os.path.exists(os.path.join(current_dir, 'compose.yaml')):
            return current_dir
        current_dir = os.path.dirname(current_dir)
    return os.getcwd()

def get_base_image_from_compose(compose_file_path):
    """Extract the base image from the dev service in compose.yaml, handling build contexts."""
    with open(compose_file_path, 'r') as file:
        compose_data = yaml.safe_load(file)
    
    services = compose_data.get('services', {})
    
    # Check dev service first
    if 'dev' in services:
        dev_service = services['dev']
        
        # Case 1: Service uses a pre-built image
        if 'image' in dev_service:
            return dev_service['image']
        
        # Case 2: Service uses build context
        elif 'build' in dev_service:
            build_config = dev_service['build']
            
            # Get dockerfile path and target
            target = None
            if isinstance(build_config, str):
                # Simple build context
                dockerfile_path = os.path.join(os.path.dirname(compose_file_path), build_config, 'Dockerfile')
            elif isinstance(build_config, dict):
                # Complex build configuration
                context = build_config.get('context', '.')
                dockerfile = build_config.get('dockerfile', 'Dockerfile')
                target = build_config.get('target')  # Get target if specified
                
                # Handle relative paths
                if not os.path.isabs(context):
                    context = os.path.join(os.path.dirname(compose_file_path), context)
                
                dockerfile_path = os.path.join(context, dockerfile)
            else:
                print("WARNING: Unsupported build configuration format")
                return None
            
            # Try to extract base image from Dockerfile
            base_image = extract_base_image_from_dockerfile(dockerfile_path, target)
            if base_image:
                print(f"Found base image '{base_image}' from Dockerfile: {dockerfile_path}")
                return base_image
            else:
                print(f"WARNING: Could not extract base image from Dockerfile: {dockerfile_path}")
                return None
    
    # Fallback to first service with an image
    for service_name, service_data in services.items():
        if 'image' in service_data:
            print(f"No dev service found, using image from '{service_name}' service")
            return service_data['image']
    
    return None

def parse_dockerfile_stages(dockerfile_path):
    """Parse a Dockerfile and extract all FROM statements with their stage names and base images."""
    if not os.path.exists(dockerfile_path):
        print(f"Dockerfile not found at: {dockerfile_path}")
        return []
    
    try:
        with open(dockerfile_path, 'r') as f:
            lines = f.readlines()
        
        stages = []
        
        # Look for FROM statements
        for line_num, line in enumerate(lines, 1):
            line = line.strip()
            
            # Skip comments and empty lines
            if not line or line.startswith('#'):
                continue
            
            # Look for FROM statements
            if line.upper().startswith('FROM '):
                parts = line.split()
                if len(parts) >= 2:
                    base_image = parts[1]
                    stage_name = None
                    
                    # Check if this is a multi-stage build with AS clause
                    if len(parts) >= 4 and parts[2].upper() == 'AS':
                        stage_name = parts[3]
                    
                    # Skip if this is referencing a previous stage (not a real image)
                    if not any(c in base_image for c in [':', '/', '.']) and base_image.islower():
                        # This looks like a stage reference, not a real image
                        continue
                    
                    stages.append({
                        'line_number': line_num,
                        'base_image': base_image,
                        'stage_name': stage_name,
                        'full_line': line
                    })
        
        return stages
        
    except Exception as e:
        print(f"Error reading Dockerfile {dockerfile_path}: {e}")
        return []

def prompt_user_for_stage_selection(stages):
    """Prompt user to select which stage they want to use as the base."""
    print("\n" + "="*60)
    print("MULTI-STAGE DOCKERFILE DETECTED")
    print("="*60)
    print("Multiple FROM statements found. Please select which stage to use as the base:")
    print()
    
    # Display options
    for i, stage in enumerate(stages, 1):
        stage_info = f"Stage {i}: {stage['base_image']}"
        if stage['stage_name']:
            stage_info += f" (named: {stage['stage_name']})"
        stage_info += f" [line {stage['line_number']}]"
        print(f"  {i}. {stage_info}")
    
    print(f"  {len(stages) + 1}. Use final stage (default)")
    print()
    
    while True:
        try:
            choice = input(f"Enter your choice (1-{len(stages) + 1}) [default: {len(stages) + 1}]: ").strip()
            
            # Default to final stage if empty input
            if not choice:
                choice = str(len(stages) + 1)
            
            choice_num = int(choice)
            
            if 1 <= choice_num <= len(stages):
                selected_stage = stages[choice_num - 1]
                print(f"\nSelected: {selected_stage['base_image']}")
                if selected_stage['stage_name']:
                    print(f"Stage name: {selected_stage['stage_name']}")
                return selected_stage['base_image']
            elif choice_num == len(stages) + 1:
                # Use final stage
                final_stage = stages[-1]
                print(f"\nUsing final stage: {final_stage['base_image']}")
                if final_stage['stage_name']:
                    print(f"Stage name: {final_stage['stage_name']}")
                return final_stage['base_image']
            else:
                print(f"Invalid choice. Please enter a number between 1 and {len(stages) + 1}")
                
        except ValueError:
            print("Invalid input. Please enter a number.")
        except KeyboardInterrupt:
            print("\nOperation cancelled by user.")
            return None

def extract_base_image_from_dockerfile(dockerfile_path, target_stage=None):
    """Extract the base image (FROM statement) from a Dockerfile, with user selection for multi-stage builds."""
    stages = parse_dockerfile_stages(dockerfile_path)
    
    if not stages:
        print(f"No suitable FROM statements found in {dockerfile_path}")
        return None
    
    # If only one stage, use it
    if len(stages) == 1:
        stage = stages[0]
        print(f"Found single stage: {stage['base_image']}")
        if stage['stage_name']:
            print(f"Stage name: {stage['stage_name']}")
        return stage['base_image']
    
    # If a specific target stage was specified in compose.yaml, use that
    if target_stage:
        for stage in stages:
            if stage['stage_name'] == target_stage:
                print(f"Using specified target stage '{target_stage}': {stage['base_image']}")
                return stage['base_image']
        
        print(f"WARNING: Target stage '{target_stage}' not found in Dockerfile")
        print("Available stages:")
        for stage in stages:
            if stage['stage_name']:
                print(f"  - {stage['stage_name']}")
        print("Falling back to user selection...")
    
    # Multiple stages found - prompt user for selection
    return prompt_user_for_stage_selection(stages)

def generate_dev_image_name(project_root, base_image):
    """Generate a unique dev image name based on project and base image."""
    project_name = os.path.basename(project_root)
    
    # Create a short hash of the base image to handle version changes
    # Also include dockerfile path in hash if it's a local build
    hash_input = base_image
    
    # If base_image looks like a local build result, include project info
    if ':' not in base_image or base_image.startswith('localhost/'):
        hash_input = f"{project_name}:{base_image}"
    
    base_hash = hashlib.md5(hash_input.encode()).hexdigest()[:8]
    
    return f"local/{project_name}-nvim-dev:{base_hash}"

def check_dev_image_exists(image_name):
    """Check if the dev image already exists locally."""
    result = subprocess.run([
        "podman", "images", "--format", "{{.Repository}}:{{.Tag}}", image_name
    ], capture_output=True, text=True, check=False)
    
    return image_name in result.stdout

def create_dockerfile_content(base_image):
    """Generate Dockerfile content for the dev image."""
    dockerfile_content = f'''# Auto-generated Dockerfile for Neovim development
FROM {base_image}

# Install development tools in one efficient layer
RUN dnf install -y \\
    --setopt=deltarpm=false \\
    --setopt=install_weak_deps=false \\
    --setopt=fastestmirror=true \\
    clang-tools-extra \\
    llvm \\
    xclip \\
    cmake \\
    git 

# Pre-create neovim directories
RUN mkdir -p /root/.config/nvim/lua/lsp \\
             /root/.local/share/nvim \\
             /root/.local/state/nvim \\
             /root/.cache/nvim

# Create marker file to indicate this is a dev-ready container
RUN touch /tmp/.nvim_dev_ready

# Keep same working directory as base
WORKDIR /workdir
'''
    return dockerfile_content

def build_dev_image(project_root, base_image, dev_image_name):
    """Build the dev image with LSP tools pre-installed."""
    print(f"Building development image: {dev_image_name}")
    print(f"Base image: {base_image}")
    
    # Create temporary Dockerfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.Dockerfile', delete=False) as f:
        dockerfile_content = create_dockerfile_content(base_image)
        f.write(dockerfile_content)
        dockerfile_path = f.name
    
    try:
        # Build the image
        subprocess.run([
            "podman", "build",
            "-f", dockerfile_path,
            "-t", dev_image_name,
            project_root  # Use project root as build context
        ], check=True, cwd=project_root)
        
        print(f"✅ Successfully built dev image: {dev_image_name}")
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"❌ Failed to build dev image: {e}")
        return False
    finally:
        # Clean up temporary Dockerfile
        os.unlink(dockerfile_path)

def update_compose_for_nvim_service(compose_file_path, dev_image_name):
    """Update compose file to use the dev image for nvim service."""
    with open(compose_file_path, 'r') as file:
        compose_data = yaml.safe_load(file)
    
    services = compose_data.get('services', {})
    
    # If nvim service exists, update its image
    if 'nvim' in services:
        services['nvim']['image'] = dev_image_name
        print(f"Updated nvim service to use image: {dev_image_name}")
    
    # Write back to compose file
    with open(compose_file_path, 'w') as file:
        yaml.dump(compose_data, file, default_flow_style=False, sort_keys=False)
    
    return True

def check_package_installed(container_name, package_name):
    """Check if a package is already installed in the container."""
    result = subprocess.run([
        "podman", "exec", container_name,
        "rpm", "-q", package_name
    ], capture_output=True, text=True, check=False)
    return result.returncode == 0

def install_packages_if_needed(container_name, packages):
    """Install packages only if they're not already installed."""
    missing_packages = []
    
    print("Checking which packages need to be installed...")
    for package in packages:
        if not check_package_installed(container_name, package):
            missing_packages.append(package)
            print(f"  {package}: MISSING")
        else:
            print(f"  {package}: ALREADY INSTALLED")
    
    if missing_packages:
        print(f"Installing missing packages: {', '.join(missing_packages)}")
        subprocess.run([
            "podman", "exec", container_name,
            "dnf", "install", "-y",
            "--setopt=deltarpm=false",
            "--setopt=install_weak_deps=false", 
            "--setopt=fastestmirror=true"
        ] + missing_packages, check=True)
        print("Package installation complete!")
    else:
        print("All required packages are already installed!")

def ensure_dev_image(project_root, compose_file_path):
    """Ensure a dev image exists for this project, creating it if necessary."""
    print("🔍 Checking for project-specific dev image...")
    
    # Get base image from compose file
    base_image = get_base_image_from_compose(compose_file_path)
    if not base_image:
        print("❌ Could not determine base image from compose file")
        return None
    
    # Generate dev image name
    dev_image_name = generate_dev_image_name(project_root, base_image)
    
    # Check if dev image already exists
    if check_dev_image_exists(dev_image_name):
        print(f"✅ Found existing dev image: {dev_image_name}")
        return dev_image_name
    
    # Build the dev image
    print(f"🔨 Building new dev image for this project...")
    if build_dev_image(project_root, base_image, dev_image_name):
        return dev_image_name
    else:
        print("❌ Failed to build dev image, falling back to base image")
        return None

def ensure_dev_image_with_stage_selection(project_root, compose_file_path, force_stage_selection=False):
    """
    Ensure a dev image exists for this project with optional stage selection.
    This version includes the enhanced stage selection functionality.
    """
    print("🔍 Checking for project-specific dev image...")
    
    # Get base image from compose file, with possible stage selection
    base_image = get_base_image_from_compose_with_selection(compose_file_path, force_stage_selection)
    if not base_image:
        print("❌ Could not determine base image from compose file")
        return None
    
    # Generate dev image name
    dev_image_name = generate_dev_image_name(project_root, base_image)
    
    # Check if dev image already exists
    if check_dev_image_exists(dev_image_name):
        print(f"✅ Found existing dev image: {dev_image_name}")
        return dev_image_name
    
    # Build the dev image
    print(f"🔨 Building new dev image for this project...")
    if build_dev_image(project_root, base_image, dev_image_name):
        return dev_image_name
    else:
        print("❌ Failed to build dev image, falling back to base image")
        return None

def get_base_image_from_compose_with_selection(compose_file_path, force_stage_selection=False):
    """
    Enhanced version of get_base_image_from_compose that supports stage selection.
    """
    with open(compose_file_path, 'r') as file:
        compose_data = yaml.safe_load(file)
    
    services = compose_data.get('services', {})
    
    # Check dev service first
    if 'dev' in services:
        dev_service = services['dev']
        
        # Case 1: Service uses a pre-built image
        if 'image' in dev_service:
            return dev_service['image']
        
        # Case 2: Service uses build context
        elif 'build' in dev_service:
            build_config = dev_service['build']
            
            # Get dockerfile path and target
            target = None
            if isinstance(build_config, str):
                # Simple build context
                dockerfile_path = os.path.join(os.path.dirname(compose_file_path), build_config, 'Dockerfile')
            elif isinstance(build_config, dict):
                # Complex build configuration
                context = build_config.get('context', '.')
                dockerfile = build_config.get('dockerfile', 'Dockerfile')
                target = build_config.get('target')  # Get target if specified
                
                # Handle relative paths
                if not os.path.isabs(context):
                    context = os.path.join(os.path.dirname(compose_file_path), context)
                
                dockerfile_path = os.path.join(context, dockerfile)
            else:
                print("WARNING: Unsupported build configuration format")
                return None
            
            # Try to extract base image from Dockerfile with potential stage selection
            base_image = extract_base_image_from_dockerfile_with_selection(
                dockerfile_path, target, force_stage_selection
            )
            if base_image:
                print(f"Found base image '{base_image}' from Dockerfile: {dockerfile_path}")
                return base_image
            else:
                print(f"WARNING: Could not extract base image from Dockerfile: {dockerfile_path}")
                return None
    
    # Fallback to first service with an image
    for service_name, service_data in services.items():
        if 'image' in service_data:
            print(f"No dev service found, using image from '{service_name}' service")
            return service_data['image']
    
    return None

def extract_base_image_from_dockerfile_with_selection(dockerfile_path, target_stage=None, force_stage_selection=False):
    """
    Enhanced version that allows forcing stage selection even for single-stage builds.
    """
    stages = parse_dockerfile_stages(dockerfile_path)
    
    if not stages:
        print(f"No suitable FROM statements found in {dockerfile_path}")
        return None
    
    # If force_stage_selection is enabled, always prompt regardless of stage count
    if force_stage_selection:
        return prompt_user_for_stage_selection(stages)
    
    # If only one stage, use it (unless forcing selection)
    if len(stages) == 1:
        stage = stages[0]
        print(f"Found single stage: {stage['base_image']}")
        if stage['stage_name']:
            print(f"Stage name: {stage['stage_name']}")
        return stage['base_image']
    
    # If a specific target stage was specified in compose.yaml, use that
    if target_stage:
        for stage in stages:
            if stage['stage_name'] == target_stage:
                print(f"Using specified target stage '{target_stage}': {stage['base_image']}")
                return stage['base_image']
        
        print(f"WARNING: Target stage '{target_stage}' not found in Dockerfile")
        print("Available stages:")
        for stage in stages:
            if stage['stage_name']:
                print(f"  - {stage['stage_name']}")
        print("Falling back to user selection...")
    
    # Multiple stages found - prompt user for selection
    return prompt_user_for_stage_selection(stages)

def setup_clangd_lsp(container_name, neovim_config_dir="/root/.config/nvim", project_root_dir="/workdir"):
    """
    Set up clangd LSP for C/C++ autocompletion in a RHEL 8 container.
    Now with automatic dev image creation and caching.
    """
    print("Setting up clangd LSP in container...")
    
    # Get project root and ensure dev image exists
    project_root = get_project_root()
    compose_file_path = os.path.join(project_root, 'compose.yaml')
    
    # Try to create/use dev image
    dev_image_name = ensure_dev_image(project_root, compose_file_path)
    
    # Check if this is a pre-built dev container
    dev_ready_check = subprocess.run([
        "podman", "exec", container_name,
        "test", "-f", "/tmp/.nvim_dev_ready"
    ], check=False)
    
    if dev_ready_check.returncode == 0:
        print("✅ Using pre-built development container - packages already installed!")
    else:
        print("Installing packages in container...")
        # Install required packages
        required_packages = ["clang-tools-extra", "llvm", "xclip"]
        install_packages_if_needed(container_name, required_packages)
        
        # Optional: Install build tools if not present and needed
        optional_packages = []
        
        # Check if we need CMake (if CMakeLists.txt exists)
        cmake_needed = subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", f"{project_root_dir}/CMakeLists.txt"
        ], check=False).returncode == 0
        
        # Check if we need Bear (if Makefile exists but no CMakeLists.txt)
        bear_needed = (not cmake_needed and 
                      subprocess.run([
                          "podman", "exec", container_name,
                          "test", "-f", f"{project_root_dir}/Makefile"
                      ], check=False).returncode == 0)
        
        if cmake_needed and not check_package_installed(container_name, "cmake"):
            optional_packages.append("cmake")
        if bear_needed and not check_package_installed(container_name, "bear"):
            optional_packages.append("bear")
        
        if optional_packages:
            install_packages_if_needed(container_name, optional_packages)
    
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
    result = subprocess.run([
        "podman", "exec", container_name,
        "test", "-f", f"{neovim_config_dir}/init.lua"
    ], check=False)
    
    if result.returncode == 0:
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
                subprocess.run([
                    "podman", "exec", "-w", project_root_dir, container_name,
                    "bash", "-c", "ln -sf $(find . -name 'compile_commands.json' | head -1) ./compile_commands.json"
                ], check=True)
                print("Successfully generated compile_commands.json using CMake")
            except subprocess.CalledProcessError:
                print("WARNING: Failed to generate compile_commands.json with CMake")
        
        # Check for Makefile
        elif subprocess.run([
            "podman", "exec", container_name,
            "test", "-f", f"{project_root_dir}/Makefile"
        ], check=False).returncode == 0:
            print("Make project detected, using Bear to generate compile_commands.json...")
            try:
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
    
    # If we created a dev image, suggest using it for the nvim service
    if dev_image_name:
        print(f"\n💡 TIP: For faster future startups, consider updating your compose.yaml")
        print(f"nvim service to use the dev image: {dev_image_name}")
        
        # Optionally auto-update the compose file
        # update_compose_for_nvim_service(compose_file_path, dev_image_name)
    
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
