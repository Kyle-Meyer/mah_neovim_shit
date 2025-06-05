#!/usr/bin/env python3
import os
import subprocess
import shutil
import urllib.request
import tarfile
import argparse
import sys

def download_file(url, destination):
    """Download a file with progress indication."""
    print(f"Downloading {url}...")
    try:
        urllib.request.urlretrieve(url, destination)
        print(f"Downloaded to {destination}")
        return True
    except Exception as e:
        print(f"Error downloading {url}: {e}")
        return False

def extract_tarfile(tar_path, extract_to):
    """Extract a tar file."""
    print(f"Extracting {tar_path}...")
    try:
        with tarfile.open(tar_path, 'r:*') as tar:
            tar.extractall(extract_to)
        return True
    except Exception as e:
        print(f"Error extracting {tar_path}: {e}")
        return False

def copy_directory_contents(src, dst):
    """Copy contents of source directory to destination directory."""
    if not os.path.exists(src):
        print(f"Warning: Source directory {src} does not exist")
        return False
    
    os.makedirs(dst, exist_ok=True)
    
    try:
        for item in os.listdir(src):
            src_item = os.path.join(src, item)
            dst_item = os.path.join(dst, item)
            
            if os.path.isdir(src_item):
                shutil.copytree(src_item, dst_item, dirs_exist_ok=True)
            else:
                shutil.copy2(src_item, dst_item)
        return True
    except Exception as e:
        print(f"Error copying from {src} to {dst}: {e}")
        return False

def make_executable(directory):
    """Make all files in bin directory executable."""
    bin_dir = os.path.join(directory, 'bin')
    if os.path.exists(bin_dir):
        for file in os.listdir(bin_dir):
            file_path = os.path.join(bin_dir, file)
            if os.path.isfile(file_path):
                os.chmod(file_path, 0o755)

def setup_llvm_tools_via_container(tools_dir, llvm_version="17.0.6"):
    """Set up LLVM/Clang tools by building them in a RHEL 8 container."""
    print(f"Setting up LLVM {llvm_version} tools via RHEL 8 container...")
    
    # Create a temporary container to build the tools
    temp_container_name = "temp-llvm-builder"
    
    print("Creating temporary RHEL 8 container for building tools...")
    try:
        # Remove any existing temp container
        subprocess.run(["podman", "rm", "-f", temp_container_name], 
                      capture_output=True, check=False)
        
        # Create and run a RHEL 8 container with tools directory mounted
        subprocess.run([
            "podman", "run", "-d", "--name", temp_container_name,
            "-v", f"{tools_dir}:/opt/output:rw",
            "registry.access.redhat.com/ubi8/ubi:latest",
            "sleep", "3600"
        ], check=True)
        
        print("Installing development tools in container...")
        # Enable required repositories and install tools
        subprocess.run([
            "podman", "exec", temp_container_name,
            "dnf", "install", "-y", "dnf-plugins-core"
        ], check=True)
        
        subprocess.run([
            "podman", "exec", temp_container_name,
            "dnf", "config-manager", "--set-enabled", "codeready-builder-for-rhel-8-*-rpms"
        ], check=False)  # This might fail in UBI, that's OK
        
        subprocess.run([
            "podman", "exec", temp_container_name,
            "dnf", "install", "-y", 
            "clang-tools-extra", "clang", "llvm", "llvm-devel", 
            "bear", "cmake", "make", "gcc", "gcc-c++"
        ], check=True)
        
        print("Copying tools to output directory...")
        # Copy the installed tools to our output directory
        copy_commands = [
            # Create directory structure
            "mkdir -p /opt/output/bin /opt/output/lib /opt/output/share /opt/output/include",
            
            # Copy binaries
            "cp /usr/bin/clangd /opt/output/bin/ 2>/dev/null || true",
            "cp /usr/bin/clang* /opt/output/bin/ 2>/dev/null || true", 
            "cp /usr/bin/llvm* /opt/output/bin/ 2>/dev/null || true",
            "cp /usr/bin/bear /opt/output/bin/ 2>/dev/null || true",
            
            # Copy libraries
            "cp -r /usr/lib64/clang* /opt/output/lib/ 2>/dev/null || true",
            "cp -r /usr/share/clang* /opt/output/share/ 2>/dev/null || true",
            "cp -r /usr/include/clang* /opt/output/include/ 2>/dev/null || true",
            
            # Copy any additional libraries that might be needed
            "cp /usr/lib64/libclang*.so* /opt/output/lib/ 2>/dev/null || true",
            
            # Make everything executable
            "chmod +x /opt/output/bin/*",
            
            # List what we copied
            "echo 'Installed tools:' && ls -la /opt/output/bin/"
        ]
        
        for cmd in copy_commands:
            subprocess.run([
                "podman", "exec", temp_container_name,
                "bash", "-c", cmd
            ], check=False)  # Don't fail if some files don't exist
        
        print("Cleaning up temporary container...")
        subprocess.run(["podman", "rm", "-f", temp_container_name], check=True)
        
        return True
        
    except subprocess.CalledProcessError as e:
        print(f"Error setting up tools via container: {e}")
        # Clean up on error
        subprocess.run(["podman", "rm", "-f", temp_container_name], 
                      capture_output=True, check=False)
        return False

def setup_llvm_tools_prebuilt(tools_dir, llvm_version="17.0.6", temp_dir="/tmp"):
    """Download and set up pre-built LLVM/Clang tools (try RHEL compatible versions)."""
    print(f"Setting up LLVM {llvm_version} tools from pre-built binaries...")
    
    # Try different pre-built options in order of preference for RHEL 8 compatibility
    llvm_options = [
        # Try older Ubuntu version first (more compatible)
        f"clang+llvm-{llvm_version}-x86_64-linux-gnu-ubuntu-18.04.tar.xz",
        # Try generic Linux version
        f"clang+llvm-{llvm_version}-x86_64-unknown-linux-gnu.tar.xz",
        # Fallback to newer Ubuntu 
        f"clang+llvm-{llvm_version}-x86_64-linux-gnu-ubuntu-22.04.tar.xz"
    ]
    
    for llvm_archive in llvm_options:
        print(f"Trying {llvm_archive}...")
        llvm_url = f"https://github.com/llvm/llvm-project/releases/download/llvmorg-{llvm_version}/{llvm_archive}"
        
        # Download paths
        download_path = os.path.join(temp_dir, llvm_archive)
        extract_path = os.path.join(temp_dir, "llvm_extract")
        
        # Try to download this version
        if not download_file(llvm_url, download_path):
            print(f"Failed to download {llvm_archive}, trying next option...")
            continue
        
        # Extract LLVM
        os.makedirs(extract_path, exist_ok=True)
        if not extract_tarfile(download_path, extract_path):
            print(f"Failed to extract {llvm_archive}, trying next option...")
            # Clean up and try next
            try:
                os.remove(download_path)
                shutil.rmtree(extract_path)
            except:
                pass
            continue
        
        # Find the extracted directory
        extracted_dirs = [d for d in os.listdir(extract_path) if os.path.isdir(os.path.join(extract_path, d))]
        if not extracted_dirs:
            print("Error: Could not find extracted LLVM directory")
            continue
        
        llvm_extracted_dir = os.path.join(extract_path, extracted_dirs[0])
        print(f"LLVM extracted to: {llvm_extracted_dir}")
        
        # Copy contents to tools directory
        success = True
        for subdir in ['bin', 'lib', 'share', 'include']:
            src_dir = os.path.join(llvm_extracted_dir, subdir)
            dst_dir = os.path.join(tools_dir, subdir)
            
            if os.path.exists(src_dir):
                print(f"Copying {subdir} directory...")
                if not copy_directory_contents(src_dir, dst_dir):
                    success = False
                    break
        
        if success:
            # Make binaries executable
            make_executable(tools_dir)
            
            # Clean up
            try:
                os.remove(download_path)
                shutil.rmtree(extract_path)
            except Exception as e:
                print(f"Warning: Could not clean up temporary files: {e}")
            
            return True
        else:
            print(f"Failed to copy files from {llvm_archive}, trying next option...")
            # Clean up and try next
            try:
                os.remove(download_path)
                shutil.rmtree(extract_path)
            except:
                pass
    
    print("All pre-built options failed")
    return False

def setup_additional_tools(tools_dir):
    """Set up additional tools that might be useful."""
    print("Setting up additional tools...")
    
    # Create a simple script to add tools to PATH
    path_script = os.path.join(tools_dir, "setup_path.sh")
    with open(path_script, 'w') as f:
        f.write('''#!/bin/bash
# Add container tools to PATH
export PATH="/opt/container-tools/bin:$PATH"
export LD_LIBRARY_PATH="/opt/container-tools/lib:$LD_LIBRARY_PATH"
export PKG_CONFIG_PATH="/opt/container-tools/lib/pkgconfig:$PKG_CONFIG_PATH"

echo "Container tools added to PATH"
echo "clangd location: $(which clangd)"
''')
    os.chmod(path_script, 0o755)
    
    # Create a test script
    test_script = os.path.join(tools_dir, "test-tools.sh")
    with open(test_script, 'w') as f:
        f.write('''#!/bin/bash
echo "Testing container tools..."
echo "==========================="

# Test clangd
if [ -f "/opt/container-tools/bin/clangd" ]; then
    echo "✓ clangd found"
    /opt/container-tools/bin/clangd --version | head -1
else
    echo "✗ clangd not found"
fi

# Test clang
if [ -f "/opt/container-tools/bin/clang" ]; then
    echo "✓ clang found"
    /opt/container-tools/bin/clang --version | head -1
else
    echo "✗ clang not found"
fi

# Test llvm tools
echo "Available LLVM tools:"
ls -1 /opt/container-tools/bin/ | grep -E "^(clang|llvm)" | head -10

echo "==========================="
echo "Container tools test complete"
''')
    os.chmod(test_script, 0o755)

def verify_tools_setup(tools_dir):
    """Verify that tools were set up correctly."""
    print("Verifying tools setup...")
    
    # Check for essential binaries
    essential_bins = ['clangd', 'clang', 'clang++']
    all_good = True
    
    for bin_name in essential_bins:
        bin_path = os.path.join(tools_dir, 'bin', bin_name)
        if os.path.exists(bin_path) and os.access(bin_path, os.X_OK):
            print(f"✓ {bin_name} found and executable")
        else:
            print(f"✗ {bin_name} missing or not executable")
            all_good = False
    
    # Check directory sizes
    for subdir in ['bin', 'lib', 'share']:
        subdir_path = os.path.join(tools_dir, subdir)
        if os.path.exists(subdir_path):
            file_count = len([f for f in os.listdir(subdir_path) if os.path.isfile(os.path.join(subdir_path, f))])
            print(f"✓ {subdir} directory: {file_count} files")
        else:
            print(f"✗ {subdir} directory missing")
            all_good = False
    
    return all_good

def main():
    parser = argparse.ArgumentParser(description="Set up container development tools on host system")
    parser.add_argument("--tools-dir", default="/storage/kyle.meyer/container-tools", help="Base directory for container tools")
    parser.add_argument("--rhel-version", default="rhel8", help="RHEL version subdirectory")
    parser.add_argument("--llvm-version", default="17.0.6", help="LLVM version to download")
    parser.add_argument("--temp-dir", default="/tmp", help="Temporary directory for downloads")
    parser.add_argument("--force", action="store_true", help="Force reinstall even if tools directory exists")
    parser.add_argument("--verify-only", action="store_true", help="Only verify existing installation")
    parser.add_argument("--method", choices=["container", "prebuilt", "auto"], default="auto", 
                       help="Method to install tools: container (build in RHEL8), prebuilt (download binaries), auto (try prebuilt first)")
    
    args = parser.parse_args()
    
    # Full tools directory path
    rhel_tools_dir = os.path.join(args.tools_dir, args.rhel_version)
    
    print(f"Container tools setup")
    print(f"Tools directory: {rhel_tools_dir}")
    print(f"LLVM version: {args.llvm_version}")
    print(f"Installation method: {args.method}")
    print("=" * 50)
    
    # If verify-only, just run verification
    if args.verify_only:
        if os.path.exists(rhel_tools_dir):
            success = verify_tools_setup(rhel_tools_dir)
            return 0 if success else 1
        else:
            print(f"Tools directory {rhel_tools_dir} does not exist")
            return 1
    
    # Check if tools directory already exists
    if os.path.exists(rhel_tools_dir) and not args.force:
        print(f"Tools directory {rhel_tools_dir} already exists.")
        print("Use --force to reinstall or --verify-only to check installation.")
        return 1
    
    # Create tools directory structure
    print(f"Creating tools directory structure...")
    for subdir in ['bin', 'lib', 'share', 'include']:
        os.makedirs(os.path.join(rhel_tools_dir, subdir), exist_ok=True)
    
    # Set up LLVM tools based on method
    success = False
    
    if args.method == "container":
        print("Using container method (building in RHEL 8)...")
        success = setup_llvm_tools_via_container(rhel_tools_dir, args.llvm_version)
    elif args.method == "prebuilt":
        print("Using prebuilt method (downloading binaries)...")
        success = setup_llvm_tools_prebuilt(rhel_tools_dir, args.llvm_version, args.temp_dir)
    else:  # auto
        print("Trying prebuilt method first...")
        success = setup_llvm_tools_prebuilt(rhel_tools_dir, args.llvm_version, args.temp_dir)
        
        if not success:
            print("Prebuilt method failed, trying container method...")
            success = setup_llvm_tools_via_container(rhel_tools_dir, args.llvm_version)
    
    if not success:
        print("ERROR: Failed to set up LLVM tools with any method")
        return 1
    
    # Set up additional tools and scripts
    setup_additional_tools(rhel_tools_dir)
    
    # Verify installation
    if verify_tools_setup(rhel_tools_dir):
        print("\n" + "=" * 50)
        print("✓ Container tools setup completed successfully!")
        print(f"\nTools installed to: {rhel_tools_dir}")
        print("\nNext steps:")
        print("1. Run your nvim-container.py script with --setup-lsp")
        print("2. The tools will be automatically mounted and used")
        print(f"3. To test tools: {rhel_tools_dir}/test-tools.sh")
        print("\nIn your containers, tools will be available at:")
        print("  /opt/container-tools/bin/clangd")
        print("  /opt/container-tools/bin/clang")
        print("  etc.")
        return 0
    else:
        print("\n" + "=" * 50)
        print("✗ Container tools setup completed with errors!")
        print("Check the output above for issues.")
        return 1

if __name__ == "__main__":
    sys.exit(main())
