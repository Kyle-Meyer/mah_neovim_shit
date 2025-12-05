#!/usr/bin/env python3
"""
Simple container development setup script.
Copies neovim from /storage/IECDevTools and installs dev tools.
"""

import subprocess
import sys


def run_cmd(container, cmd):
    """Run command in container."""
    result = subprocess.run(
        ["podman", "exec", container] + cmd,
        capture_output=True,
        text=True
    )
    return result.returncode == 0, result.stdout, result.stderr


def get_containers():
    """Get list of running container names."""
    result = subprocess.run(
        ["podman", "ps", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=True
    )
    return [name.strip() for name in result.stdout.strip().split('\n') if name.strip()]


def select_container(containers):
    """Let user select a container."""
    print("\nRunning containers:")
    for i, name in enumerate(containers, 1):
        print(f"  [{i}] {name}")
    
    while True:
        try:
            choice = input("\nSelect container number: ").strip()
            idx = int(choice) - 1
            if 0 <= idx < len(containers):
                return containers[idx]
            print(f"Invalid choice. Enter 1-{len(containers)}")
        except ValueError:
            print("Enter a number")
        except KeyboardInterrupt:
            print("\nCancelled")
            sys.exit(0)


def copy_nvim(container):
    """Copy neovim from /storage to container."""
    print("\n📦 Copying neovim to container...")
    
    nvim_source = "/storage/kyle.meyer/neovim_for_container_stuff/extracted/squashfs-root"
    
    # Check if source exists
    success, _, _ = run_cmd(container, ["test", "-d", nvim_source])
    if not success:
        print(f"❌ {nvim_source} not found in container")
        print("   Make sure /storage is mounted")
        return False
    
    # Copy to /opt/nvim
    print("   Copying to /opt/nvim...")
    success, _, stderr = run_cmd(container, [
        "cp", "-r", nvim_source, "/opt/nvim"
    ])
    if not success:
        print(f"❌ Failed to copy: {stderr}")
        return False
    
    # Create symlink
    print("   Creating symlink...")
    run_cmd(container, ["rm", "-f", "/usr/local/bin/nvim"])
    success, _, _ = run_cmd(container, [
        "ln", "-s", "/opt/nvim/usr/bin/nvim", "/usr/local/bin/nvim"
    ])
    
    if success:
        print("✅ Neovim copied and linked")
        return True
    else:
        print("❌ Failed to create symlink")
        return False


def copy_nvim_config(container):
    """Copy neovim config from /storage to container."""
    print("\n📦 Copying neovim config...")
    
    config_source = "/storage/kyle.meyer/neovim_for_container_stuff/config/nvim"
    
    # Check if config exists
    success, _, _ = run_cmd(container, ["test", "-d", config_source])
    if not success:
        print(f"⚠️  {config_source} not found, skipping config copy")
        return False
    
    # Create .config directory
    run_cmd(container, ["mkdir", "-p", "/root/.config"])
    
    # Copy config
    success, _, stderr = run_cmd(container, [
        "cp", "-r", config_source, "/root/.config/nvim"
    ])
    
    if success:
        print("✅ Neovim config copied")
        return True
    else:
        print(f"⚠️  Failed to copy config: {stderr}")
        return False


def install_packages(container):
    """Install development packages."""
    print("\n📦 Installing packages...")
    
    packages = [
        "clang-tools-extra",  # clangd LSP
        "xclip",              # clipboard
        "git",
        "ripgrep",            # fast search
        "python3",
        "python3-pip",
    ]
    
    # Check for yum or dnf
    has_dnf, _, _ = run_cmd(container, ["which", "dnf"])
    pkg_mgr = "dnf" if has_dnf else "yum"
    
    # Install each package
    for pkg in packages:
        print(f"   Installing {pkg}...")
        subprocess.run(
            ["podman", "exec", container, pkg_mgr, "install", "-y", pkg],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )
    
    # Install Python packages for neovim
    print("   Installing Python packages...")
    subprocess.run(
        ["podman", "exec", container, "pip3", "install", "--user", "pynvim"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    
    print("✅ Packages installed")


def verify(container):
    """Verify installation."""
    print("\n🔍 Verifying...")
    
    checks = {
        "nvim": "Neovim",
        "clangd": "Clangd LSP",
        "xclip": "Clipboard",
        "rg": "Ripgrep",
    }
    
    for cmd, name in checks.items():
        success, _, _ = run_cmd(container, ["which", cmd])
        status = "✅" if success else "❌"
        print(f"   {status} {name}")


def main():
    print("Container Development Setup\n")
    
    # Get containers
    try:
        containers = get_containers()
    except subprocess.CalledProcessError:
        print("❌ Error: Could not get container list")
        print("   Make sure podman is installed")
        sys.exit(1)
    
    if not containers:
        print("❌ No running containers found")
        print("\nStart a container with /storage mounted:")
        print("   podman run -it --name my_container -v /storage:/storage:Z image:tag")
        sys.exit(1)
    
    # Select container
    container = select_container(containers)
    print(f"\n✅ Selected: {container}")
    
    # Copy neovim
    if not copy_nvim(container):
        print("\n❌ Failed to setup neovim")
        sys.exit(1)
    
    # Copy config (optional)
    copy_nvim_config(container)
    
    # Install packages
    install_packages(container)
    
    # Verify
    verify(container)
    
    print(f"\n✅ Setup complete!")
    print(f"\nTo use:")
    print(f"   podman exec -it {container} bash")
    print(f"   nvim")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nCancelled")
        sys.exit(0)
