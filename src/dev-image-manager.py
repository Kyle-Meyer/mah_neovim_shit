#!/usr/bin/env python3
"""
Development Image Manager for Neovim Containers

This utility helps manage development images created by the nvim-container system.
"""

import os
import subprocess
import argparse
import yaml
import json
from datetime import datetime
import sys

def list_dev_images():
    """List all development images with details."""
    print("📋 Development Images:")
    print("-" * 80)
    
    result = subprocess.run([
        "podman", "images", "--format", "json",
        "--filter", "reference=local/*-nvim-dev:*"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode != 0:
        print("Error listing images")
        return
    
    if not result.stdout.strip():
        print("No development images found")
        return
    
    images = []
    for line in result.stdout.strip().split('\n'):
        if line:
            try:
                images.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    
    if not images:
        print("No development images found")
        return
    
    # Sort by created date
    images.sort(key=lambda x: x.get('Created', 0), reverse=True)
    
    total_size = 0
    for img in images:
        repo = img.get('Repository', 'unknown')
        tag = img.get('Tag', 'unknown')
        size = img.get('Size', 0)
        created = img.get('Created', 0)
        
        # Convert size to human readable
        size_mb = size / (1024 * 1024)
        total_size += size
        
        # Convert timestamp to readable date
        if created:
            created_date = datetime.fromtimestamp(created).strftime('%Y-%m-%d %H:%M')
        else:
            created_date = 'unknown'
        
        # Extract project name from image name
        project_name = repo.replace('local/', '').replace('-nvim-dev', '')
        
        print(f"Project: {project_name}")
        print(f"  Image: {repo}:{tag}")
        print(f"  Size:  {size_mb:.1f} MB")
        print(f"  Created: {created_date}")
        print()
    
    total_size_mb = total_size / (1024 * 1024)
    print(f"Total: {len(images)} images, {total_size_mb:.1f} MB")

def cleanup_images(pattern=None, older_than_days=None, confirm=True):
    """Clean up development images based on criteria."""
    
    # Get all dev images
    result = subprocess.run([
        "podman", "images", "--format", "json",
        "--filter", "reference=local/*-nvim-dev:*"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode != 0:
        print("Error listing images")
        return
    
    if not result.stdout.strip():
        print("No development images found to clean up")
        return
    
    images = []
    for line in result.stdout.strip().split('\n'):
        if line:
            try:
                images.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    
    if not images:
        print("No development images found to clean up")
        return
    
    # Filter images based on criteria
    images_to_remove = []
    current_time = datetime.now().timestamp()
    
    for img in images:
        repo = img.get('Repository', '')
        tag = img.get('Tag', '')
        created = img.get('Created', 0)
        
        # Apply pattern filter
        if pattern and pattern not in repo:
            continue
        
        # Apply age filter
        if older_than_days:
            age_days = (current_time - created) / (24 * 3600)
            if age_days < older_than_days:
                continue
        
        images_to_remove.append(f"{repo}:{tag}")
    
    if not images_to_remove:
        print("No images match the cleanup criteria")
        return
    
    print(f"Images to remove ({len(images_to_remove)}):")
    for img in images_to_remove:
        print(f"  - {img}")
    
    if confirm:
        response = input(f"\nRemove {len(images_to_remove)} images? [y/N]: ")
        if response.lower() not in ['y', 'yes']:
            print("Cleanup cancelled")
            return
    
    # Remove images
    removed_count = 0
    for img in images_to_remove:
        result = subprocess.run(["podman", "rmi", img], 
                              capture_output=True, text=True, check=False)
        if result.returncode == 0:
            print(f"✅ Removed {img}")
            removed_count += 1
        else:
            print(f"❌ Failed to remove {img}: {result.stderr.strip()}")
    
    print(f"\nRemoved {removed_count}/{len(images_to_remove)} images")

def find_project_compose_files():
    """Find all compose.yaml files in subdirectories."""
    compose_files = []
    
    # Search current directory and subdirectories
    for root, dirs, files in os.walk('.'):
        # Skip hidden directories and common build/cache directories
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ['build', 'node_modules', '__pycache__']]
        
        if 'compose.yaml' in files:
            compose_files.append(os.path.join(root, 'compose.yaml'))
    
    return compose_files

def rebuild_project_images(project_paths=None, force=False):
    """Rebuild development images for projects."""
    
    if project_paths is None:
        # Auto-discover projects
        compose_files = find_project_compose_files()
        project_paths = [os.path.dirname(f) for f in compose_files]
    
    if not project_paths:
        print("No projects found with compose.yaml files")
        return
    
    print(f"Found {len(project_paths)} projects:")
    for path in project_paths:
        print(f"  - {os.path.abspath(path)}")
    
    if not force:
        response = input(f"\nRebuild dev images for {len(project_paths)} projects? [y/N]: ")
        if response.lower() not in ['y', 'yes']:
            print("Rebuild cancelled")
            return
    
    # Import the setup_lsp functions
    try:
        sys.path.append(os.path.dirname(os.path.abspath(__file__)))
        from setup_lsp import ensure_dev_image, get_base_image_from_compose, generate_dev_image_name
    except ImportError:
        print("Error: Cannot import setup_lsp module. Make sure setup_lsp.py is in the same directory.")
        return
    
    rebuilt_count = 0
    for project_path in project_paths:
        project_path = os.path.abspath(project_path)
        compose_file = os.path.join(project_path, 'compose.yaml')
        
        if not os.path.exists(compose_file):
            continue
        
        print(f"\n🔨 Building dev image for: {os.path.basename(project_path)}")
        
        try:
            # Force rebuild by removing existing image first
            base_image = get_base_image_from_compose(compose_file)
            if base_image:
                dev_image_name = generate_dev_image_name(project_path, base_image)
                subprocess.run(["podman", "rmi", dev_image_name], 
                             capture_output=True, check=False)
                
                # Build new image
                result_image = ensure_dev_image(project_path, compose_file)
                if result_image:
                    print(f"✅ Built: {result_image}")
                    rebuilt_count += 1
                else:
                    print(f"❌ Failed to build dev image for {os.path.basename(project_path)}")
            else:
                print(f"⚠️  Skipped: No base image found in {os.path.basename(project_path)}")
                
        except Exception as e:
            print(f"❌ Error building dev image for {os.path.basename(project_path)}: {e}")
    
    print(f"\n🎉 Successfully rebuilt {rebuilt_count}/{len(project_paths)} dev images")

def show_disk_usage():
    """Show disk usage of development images."""
    result = subprocess.run([
        "podman", "system", "df", "--format", "json"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        try:
            data = json.loads(result.stdout)
            images_data = data.get('Images', {})
            print(f"Total Images Size: {images_data.get('Size', 'Unknown')}")
            print(f"Reclaimable: {images_data.get('Reclaimable', 'Unknown')}")
        except json.JSONDecodeError:
            print("Could not parse system info")
    
    # Show dev images specifically
    result = subprocess.run([
        "podman", "images", "--format", "{{.Size}}",
        "--filter", "reference=local/*-nvim-dev:*"
    ], capture_output=True, text=True, check=False)
    
    if result.stdout.strip():
        sizes = result.stdout.strip().split('\n')
        total_mb = 0
        for size_str in sizes:
            if 'MB' in size_str:
                total_mb += float(size_str.replace('MB', ''))
            elif 'GB' in size_str:
                total_mb += float(size_str.replace('GB', '')) * 1024
        
        print(f"Development Images: ~{total_mb:.1f} MB")

def main():
    parser = argparse.ArgumentParser(description="Manage Neovim development container images")
    
    subparsers = parser.add_subparsers(dest='command', help='Available commands')
    
    # List command
    list_parser = subparsers.add_parser('list', help='List all development images')
    
    # Cleanup command
    cleanup_parser = subparsers.add_parser('cleanup', help='Clean up development images')
    cleanup_parser.add_argument('--pattern', help='Only remove images matching this pattern')
    cleanup_parser.add_argument('--older-than', type=int, help='Remove images older than N days')
    cleanup_parser.add_argument('--yes', action='store_true', help='Skip confirmation prompt')
    
    # Rebuild command
    rebuild_parser = subparsers.add_parser('rebuild', help='Rebuild development images')
    rebuild_parser.add_argument('projects', nargs='*', help='Project directories to rebuild (default: auto-discover)')
    rebuild_parser.add_argument('--force', action='store_true', help='Skip confirmation prompt')
    
    # Disk usage command
    du_parser = subparsers.add_parser('du', help='Show disk usage')
    
    args = parser.parse_args()
    
    if args.command == 'list':
        list_dev_images()
    elif args.command == 'cleanup':
        cleanup_images(
            pattern=args.pattern,
            older_than_days=args.older_than,
            confirm=not args.yes
        )
    elif args.command == 'rebuild':
        rebuild_project_images(
            project_paths=args.projects if args.projects else None,
            force=args.force
        )
    elif args.command == 'du':
        show_disk_usage()
    else:
        parser.print_help()

if __name__ == "__main__":
    main()
