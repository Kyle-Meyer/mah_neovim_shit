#!/usr/bin/env python3
import os
import subprocess
import argparse
import yaml
import time
import json
import sys
from setup_lsp import setup_clangd_lsp, ensure_dev_image, update_compose_for_nvim_service

def find_container_name(compose_file_path):
    """Find the container name, always prioritizing 'nvim' service if it exists, then 'dev'."""
    with open(compose_file_path, 'r') as file:
        compose_data = yaml.safe_load(file)
    
    services = compose_data.get('services', {})
    
    # First check for 'nvim' service (our custom service)
    if 'nvim' in services:
        nvim_service = services['nvim']
        # If nvim service has a container_name, use it
        if 'container_name' in nvim_service:
            return nvim_service['container_name']
        # If no container_name specified, generate the expected podman-compose name
        else:
            # podman-compose generates names like: {project_directory}_nvim_1
            project_dir = os.path.basename(os.path.dirname(os.path.abspath(compose_file_path)))
            return f"{project_dir}_nvim_1"
    
    # Then check for 'dev' service
    if 'dev' in services:
        dev_service = services['dev']
        # If dev service has a container_name, use it
        if 'container_name' in dev_service:
            return dev_service['container_name']
        # If no container_name specified, generate the expected podman-compose name
        else:
            # podman-compose generates names like: {project_directory}_dev_1
            project_dir = os.path.basename(os.path.dirname(os.path.abspath(compose_file_path)))
            return f"{project_dir}_dev_1"
    
    # Fallback to original logic if no 'nvim' or 'dev' service exists
    # Find the first container with a container_name specified
    for service_name, service_data in services.items():
        if 'container_name' in service_data:
            return service_data['container_name']
    
    # If no container_name is found, return the first service name
    if services:
        return next(iter(services.keys()))
    
    return None

def resolve_actual_container_name(expected_name):
    """
    Resolve the actual running container name, handling cases where 
    podman-compose generated names might be slightly different.
    """
    # First try the expected name directly
    if is_container_running(expected_name):
        return expected_name
    
    # If that doesn't work, try to find a container with a similar name
    try:
        result = subprocess.run(
            ["podman", "ps", "--format", "{{.Names}}"],
            capture_output=True,
            text=True,
            check=True
        )
        
        running_containers = result.stdout.strip().split('\n')
        
        # Look for containers that contain the expected name or parts of it
        # This handles cases where podman-compose might use slightly different naming
        for container in running_containers:
            if expected_name in container or any(part in container for part in expected_name.split('_')):
                # Additional check: if expected_name suggests it should contain 'nvim' or 'dev'
                if ('nvim' in expected_name.lower() and 'nvim' in container.lower()) or \
                   ('dev' in expected_name.lower() and 'dev' in container.lower()):
                    return container
                elif expected_name == container:
                    return container
        
        # If no running container found, return the expected name anyway
        # (the caller will handle the case where it needs to be started)
        return expected_name
        
    except subprocess.CalledProcessError:
        return expected_name

def is_container_running(container_name):
    """Check if the container is already running."""
    try:
        result = subprocess.run(
            ["podman", "inspect", "--format", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            check=False
        )
        return result.returncode == 0 and result.stdout.strip() == "true"
    except Exception as e:
        print(f"Error checking container status: {e}")
        return False

def backup_and_add_nvim_service(compose_file_path):
    """
    Create a backup of the compose file and add an 'nvim' service based on the 'dev' service.
    Returns True if nvim service was added, False if it already exists.
    """
    # Create backup
    backup_path = f"{compose_file_path}.nvim-backup"
    if not os.path.exists(backup_path):
        subprocess.run(["cp", compose_file_path, backup_path], check=True)
        print(f"Created backup at {backup_path}")
    
    # Load compose file
    with open(compose_file_path, 'r') as file:
        compose_data = yaml.safe_load(file)
    
    services = compose_data.get('services', {})
    
    # Check if nvim service already exists
    if 'nvim' in services:
        print("'nvim' service already exists in compose file")
        return False
    
    # Check if dev service exists
    if 'dev' not in services:
        print("ERROR: No 'dev' service found in compose file to base 'nvim' service on")
        return False
    
    # Create nvim service based on dev service
    print("Creating 'nvim' service based on 'dev' service...")
    nvim_service = services['dev'].copy()
    
    # Modify container name to avoid conflicts
    project_dir = os.path.basename(os.path.dirname(os.path.abspath(compose_file_path)))
    if 'container_name' in nvim_service:
        # If dev has explicit container name, modify it for nvim
        nvim_service['container_name'] = nvim_service['container_name'].replace('dev', 'nvim')
    else:
        # Set explicit container name for nvim service
        nvim_service['container_name'] = f"{project_dir}_nvim_1"
    
    # Add the nvim service to compose data
    services['nvim'] = nvim_service
    
    # Write the modified compose file
    with open(compose_file_path, 'w') as file:
        yaml.dump(compose_data, file, default_flow_style=False, sort_keys=False)
    
    print(f"Added 'nvim' service to {compose_file_path}")
    return True

def restore_compose_backup(compose_file_path):
    """Restore the original compose file from backup."""
    backup_path = f"{compose_file_path}.nvim-backup"
    if os.path.exists(backup_path):
        subprocess.run(["cp", backup_path, compose_file_path], check=True)
        print(f"Restored {compose_file_path} from backup")
        return True
    else:
        print(f"No backup found at {backup_path}")
        return False

def extract_appimage_if_needed(appimage_path, extract_base_dir="/storage/kyle.meyer/releases"):
    """Extract AppImage contents if not already extracted."""
    # Create extraction directory in the specified base directory
    extract_dir = os.path.join(extract_base_dir, "nvim_extracted")
    squashfs_dir = os.path.join(extract_dir, "squashfs-root")
    
    # Create the extraction directory if it doesn't exist
    os.makedirs(extract_dir, exist_ok=True)
    
    if os.path.exists(squashfs_dir):
        print(f"AppImage already extracted at {squashfs_dir}")
        return squashfs_dir
    
    print(f"Extracting AppImage to {extract_dir}...")
    try:
        # Extract the AppImage to our custom directory
        result = subprocess.run([
            appimage_path, "--appimage-extract"
        ], cwd=extract_dir, capture_output=True, text=True, check=True)
        
        if os.path.exists(squashfs_dir):
            print(f"Successfully extracted AppImage to {squashfs_dir}")
            return squashfs_dir
        else:
            raise Exception("Extraction completed but squashfs-root directory not found")
            
    except subprocess.CalledProcessError as e:
        print(f"Error extracting AppImage: {e}")
        print(f"stdout: {e.stdout}")
        print(f"stderr: {e.stderr}")
        return None
    except Exception as e:
        print(f"Error extracting AppImage: {e}")
        return None


def modify_compose_for_nvim_mounts(compose_file_path, appimage_path, nvchad_config, extract_base_dir="/storage/kyle.meyer/releases", use_dev_image=True, force_stage_selection=False):
    """Modify the compose file to include Neovim-related mounts and optionally use dev image."""
    with open(compose_file_path, 'r') as file:
        compose_data = yaml.safe_load(file)
    
    # Expand user directory for NVChad config
    nvchad_config_expanded = os.path.expanduser(nvchad_config) if nvchad_config else None
    
    # Extract AppImage first
    extracted_dir = extract_appimage_if_needed(appimage_path, extract_base_dir)
    if not extracted_dir:
        raise Exception("Failed to extract AppImage")
    
    # Check if we should create/use a dev image for nvim service
    if use_dev_image:
        project_root = os.path.dirname(os.path.abspath(compose_file_path))
        
        # Import the enhanced version with stage selection
        from setup_lsp import ensure_dev_image_with_stage_selection
        
        dev_image_name = ensure_dev_image_with_stage_selection(
            project_root, 
            compose_file_path, 
            force_stage_selection=force_stage_selection
        )
        
        if dev_image_name:
            print(f"🚀 Using optimized dev image: {dev_image_name}")
            # Update nvim service to use the dev image if it exists
            services = compose_data.get('services', {})
            if 'nvim' in services:
                services['nvim']['image'] = dev_image_name
                print(f"Updated nvim service to use dev image")
    
    # Define the mounts we want to add
    nvim_mounts = [
        f"{extracted_dir}:/opt/nvim:ro",  # Mount extracted AppImage contents
    ]
    
    # Add config mounts if they exist
    if nvchad_config_expanded and os.path.exists(nvchad_config_expanded):
        nvim_mounts.append(f"{nvchad_config_expanded}:/root/.config/nvim:rw")
    
    # Add data/state/cache directories (create them if they don't exist)
    nvim_dirs = [
        ("~/.local/share/nvim", "/root/.local/share/nvim"),
        ("~/.local/state/nvim", "/root/.local/state/nvim"),
        ("~/.cache/nvim", "/root/.cache/nvim"),
    ]
    
    for host_dir, container_dir in nvim_dirs:
        expanded_host_dir = os.path.expanduser(host_dir)
        os.makedirs(expanded_host_dir, exist_ok=True)
        nvim_mounts.append(f"{expanded_host_dir}:{container_dir}:rw")
    
    # Add mounts only to the nvim service (and dev as fallback)
    services = compose_data.get('services', {})
    target_services = []
    
    if 'nvim' in services:
        target_services.append('nvim')
    elif 'dev' in services:
        target_services.append('dev')
    
    for service_name in target_services:
        service_data = services[service_name]
        if 'volumes' not in service_data:
            service_data['volumes'] = []
        
        # Remove any existing nvim-related mounts to avoid duplicates
        existing_volumes = service_data['volumes'][:]
        service_data['volumes'] = [v for v in existing_volumes if not any(
            nvim_path in str(v) for nvim_path in ['/opt/nvim', '/.config/nvim', '/.local/share/nvim', '/.local/state/nvim', '/.cache/nvim']
        )]
        
        # Add our nvim mounts
        service_data['volumes'].extend(nvim_mounts)
    
    # Write the modified compose file
    with open(compose_file_path, 'w') as file:
        yaml.dump(compose_data, file, default_flow_style=False, sort_keys=False)
    
    print("Modified compose file with Neovim mounts and dev image.")
    return True


def setup_nvim_in_container(container_name, setup_lsp=False, project_dir="/workdir"):
    """Basic setup for Neovim in the container (mainly LSP if requested)."""
    # Create a simple wrapper script in /tmp (which should be writable)
    print("Setting up nvim executable...")
    
    wrapper_script = '''#!/bin/bash
exec /opt/nvim/AppRun "$@"
'''
    
    # Create wrapper in /tmp and make it executable
    subprocess.run([
        "podman", "exec", container_name,
        "bash", "-c", f"echo '{wrapper_script}' > /tmp/nvim && chmod +x /tmp/nvim"
    ], check=True)
    
    # Check if nvim is accessible
    result = subprocess.run(
        ["podman", "exec", container_name, "/tmp/nvim", "--version"],
        capture_output=True,
        text=True,
        check=False
    )
    
    if result.returncode != 0:
        print("Warning: nvim not working properly in container.")
        print(f"Error output: {result.stderr if result.stderr else 'No error output'}")
        print(f"Stdout: {result.stdout if result.stdout else 'No stdout'}")
        
        # Try running directly from /opt/nvim/AppRun
        print("Trying to run nvim directly...")
        direct_result = subprocess.run(
            ["podman", "exec", container_name, "/opt/nvim/AppRun", "--version"],
            capture_output=True,
            text=True,
            check=False
        )
        
        if direct_result.returncode == 0:
            print("Neovim works when called directly as /opt/nvim/AppRun")
        else:
            print(f"Even direct execution failed: {direct_result.stderr}")
        
        return False
    
    print("Neovim is accessible in container at /tmp/nvim")
    
    if setup_lsp:
        print("Setting up clangd LSP...")
        setup_clangd_lsp(container_name, "/root/.config/nvim", project_dir)
    
    return True

def cleanup_dev_images(project_root=None, all_projects=False):
    """Clean up development images to save disk space."""
    if all_projects:
        print("🧹 Cleaning up all nvim development images...")
        # List all images with the local/project-nvim-dev pattern
        result = subprocess.run([
            "podman", "images", "--format", "{{.Repository}}:{{.Tag}}", 
            "--filter", "reference=local/*-nvim-dev:*"
        ], capture_output=True, text=True, check=False)
        
        if result.stdout.strip():
            images = result.stdout.strip().split('\n')
            for image in images:
                if image:
                    print(f"Removing {image}...")
                    subprocess.run(["podman", "rmi", image], check=False)
            print(f"Cleaned up {len(images)} development images")
        else:
            print("No development images found to clean up")
    
    elif project_root:
        # Clean up dev images for specific project
        compose_file_path = os.path.join(project_root, 'compose.yaml')
        if os.path.exists(compose_file_path):
            from setup_lsp import get_base_image_from_compose, generate_dev_image_name
            
            base_image = get_base_image_from_compose(compose_file_path)
            if base_image:
                dev_image_name = generate_dev_image_name(project_root, base_image)
                print(f"🧹 Cleaning up dev image for current project: {dev_image_name}")
                subprocess.run(["podman", "rmi", dev_image_name], check=False)
                print("Project dev image cleaned up")

def list_dev_images():
    """List all cached development images."""
    print("📋 Cached development images:")
    result = subprocess.run([
        "podman", "images", "--format", "table {{.Repository}}\t{{.Tag}}\t{{.Size}}\t{{.Created}}", 
        "--filter", "reference=local/*-nvim-dev:*"
    ], capture_output=True, text=True, check=False)
    
    if result.stdout.strip():
        print(result.stdout)
    else:
        print("No cached development images found")

def main():
    parser = argparse.ArgumentParser(description="Start a container with Neovim mounted and run it")
    parser.add_argument("--compose-file", default="compose.yaml", help="Path to the compose.yaml file")
    parser.add_argument("--appimage", default="/storage/kyle.meyer/neovim_for_container_stuff/neovim-lsp/resources/nvim.appimage", help="Path to the AppImage file")
    parser.add_argument("--extract-dir", default="/storage/kyle.meyer/releases", help="Directory to extract AppImage contents")
    parser.add_argument("--container-name", help="Container name (if not specified, will target 'nvim' or 'dev' service from compose file)")
    parser.add_argument("--wait", type=int, default=2, help="Time to wait after starting container (seconds)")
    parser.add_argument("--nvchad-config", default="~/.config/nvim", help="Path to NVChad config directory on host")
    parser.add_argument("--setup-only", action="store_true", help="Only set up container without running Neovim")
    parser.add_argument("--setup-lsp", action="store_true", help="Set up clangd LSP for C/C++ development")
    parser.add_argument("--project-dir", default="/workdir", help="Project directory in container")
    parser.add_argument("--no-modify-compose", action="store_true", help="Don't modify the compose file (assume mounts are already configured)")
    parser.add_argument("--restore-backup", action="store_true", help="Restore the original compose file from backup and exit")
    parser.add_argument("--service", default="nvim", help="Service name to target (default: nvim, fallback: dev)")
    
    # New dev image related options
    parser.add_argument("--no-dev-image", action="store_true", help="Don't create or use development image, use base image only")
    parser.add_argument("--force-rebuild-dev-image", action="store_true", help="Force rebuild of development image even if it exists")
    parser.add_argument("--cleanup-dev-images", action="store_true", help="Clean up development images for current project")
    parser.add_argument("--cleanup-all-dev-images", action="store_true", help="Clean up all development images")
    parser.add_argument("--list-dev-images", action="store_true", help="List all cached development images")
    
    # NEW: Stage selection options
    parser.add_argument("--select-stage", action="store_true", help="Force stage selection prompt for multi-stage Dockerfiles")
    
    args = parser.parse_args()
    
    # Handle cleanup options
    if args.cleanup_all_dev_images:
        cleanup_dev_images(all_projects=True)
        return 0
        
    if args.cleanup_dev_images:
        project_root = os.path.dirname(os.path.abspath(args.compose_file))
        cleanup_dev_images(project_root=project_root)
        return 0
        
    if args.list_dev_images:
        list_dev_images()
        return 0
    
    # Handle restore backup option
    if args.restore_backup:
        if restore_compose_backup(args.compose_file):
            print("Backup restored successfully")
            return 0
        else:
            print("Failed to restore backup")
            return 1
    
    # Check if the compose file exists
    if not os.path.exists(args.compose_file):
        print(f"Error: Compose file not found at {args.compose_file}")
        return 1
    
    # Check if the AppImage exists
    if not os.path.exists(args.appimage):
        print(f"Error: AppImage not found at {args.appimage}")
        return 1
    
    # Force rebuild dev image if requested
    if args.force_rebuild_dev_image and not args.no_dev_image:
        project_root = os.path.dirname(os.path.abspath(args.compose_file))
        from setup_lsp import get_base_image_from_compose, generate_dev_image_name
        
        base_image = get_base_image_from_compose(args.compose_file)
        if base_image:
            dev_image_name = generate_dev_image_name(project_root, base_image)
            print(f"🔄 Force rebuilding dev image: {dev_image_name}")
            subprocess.run(["podman", "rmi", dev_image_name], check=False)
    
    # Create backup and add nvim service if it doesn't exist
    print("Checking for nvim service in compose file...")
    nvim_service_added = backup_and_add_nvim_service(args.compose_file)
    
    # Determine container name if not provided
    container_name = args.container_name
    if not container_name:
        container_name = find_container_name(args.compose_file)
        if not container_name:
            print("Error: Could not determine container name from compose file")
            return 1
        print(f"Targeting container: {container_name}")
    
    # Determine which service to start based on what we're targeting
    target_service = "nvim" if "nvim" in container_name else "dev"
    
    # Resolve the actual container name (handles podman-compose naming variations)
    actual_container_name = resolve_actual_container_name(container_name)
    if actual_container_name != container_name:
        print(f"Resolved container name: {actual_container_name}")
        container_name = actual_container_name
    
    # Modify compose file to include Neovim mounts (unless disabled)
    if not args.no_modify_compose:
        use_dev_image = not args.no_dev_image
        modify_compose_for_nvim_mounts(
            args.compose_file, 
            args.appimage, 
            args.nvchad_config, 
            args.extract_dir,
            use_dev_image=use_dev_image,
            force_stage_selection=args.select_stage
        )
    
    # Check if container is already running
    container_was_running = is_container_running(container_name)
    
    if container_was_running:
        print(f"Container {container_name} is already running.")
        if not args.no_modify_compose:
            print("Note: Compose file was modified but container is already running.")
            print("You may need to restart the container for changes to take effect:")
            print(f"  podman-compose -f {args.compose_file} down {target_service} && podman-compose -f {args.compose_file} up -d {target_service}")
    else:
        # Start the target service using podman-compose
        compose_dir = os.path.dirname(os.path.abspath(args.compose_file))
        print(f"Starting {target_service} service from {args.compose_file}...")
        subprocess.run(["podman-compose", "-f", args.compose_file, "up", "-d", target_service], check=True, cwd=compose_dir)
        
        # Give the container time to start up
        print(f"Waiting {args.wait} seconds for container to start...")
        time.sleep(args.wait)
        
        # Re-resolve container name after starting (in case it was generated)
        final_container_name = resolve_actual_container_name(container_name)
        if final_container_name != container_name:
            print(f"Final container name after startup: {final_container_name}")
            container_name = final_container_name
    
    # Basic setup and LSP if requested
    setup_nvim_in_container(container_name, args.setup_lsp, args.project_dir)
    
    # If setup_only flag is set, don't exec into the container
    if args.setup_only:
        print(f"Container setup complete.")
        print(f"Run 'podman exec -it {container_name} /tmp/nvim' to use Neovim.")
        print(f"Or run 'podman exec -it {container_name} /opt/nvim/AppRun' for direct access.")
        print(f"To restore the original compose file, run: {sys.argv[0]} --restore-backup")
        
        # Show dev image info if using one
        if not args.no_dev_image:
            project_root = os.path.dirname(os.path.abspath(args.compose_file))
            from setup_lsp import get_base_image_from_compose, generate_dev_image_name, check_dev_image_exists
            
            base_image = get_base_image_from_compose(args.compose_file)
            if base_image:
                dev_image_name = generate_dev_image_name(project_root, base_image)
                if check_dev_image_exists(dev_image_name):
                    print(f"💡 Using cached dev image: {dev_image_name}")
                    print(f"To clean up dev images, run: {sys.argv[0]} --cleanup-dev-images")
        
        return 0
    
    # Exec into the container using the wrapper script
    print(f"Executing into container {container_name}...")
    print(f"To restore the original compose file later, run: {sys.argv[0]} --restore-backup")
    
    # Show helpful info about dev images
    if not args.no_dev_image:
        print(f"💡 To manage dev images, use --list-dev-images, --cleanup-dev-images, or --cleanup-all-dev-images")
    
    os.execvp("podman", ["podman", "exec", "-it", container_name, "/tmp/nvim"])
    
    return 0

if __name__ == "__main__":
    exit(main())
