#!/usr/bin/env python3
import subprocess
import sys

def debug_container_lsp(container_name):
    """Debug LSP setup in container to identify issues."""
    print("=" * 60)
    print("DEBUGGING LSP SETUP IN CONTAINER")
    print("=" * 60)
    
    # 1. Check if container tools are mounted
    print("\n1. Checking container tools mount...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "ls", "-la", "/opt/container-tools/"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        print("✓ Container tools directory exists:")
        print(result.stdout)
    else:
        print("✗ Container tools directory not found!")
        print("Make sure you mounted the tools directory correctly")
        return False
    
    # 2. Check clangd specifically
    print("\n2. Checking clangd binary...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "ls", "-la", "/opt/container-tools/bin/clangd"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        print("✓ clangd binary found:")
        print(result.stdout.strip())
    else:
        print("✗ clangd binary not found!")
        return False
    
    # 3. Test clangd execution
    print("\n3. Testing clangd execution...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "/opt/container-tools/bin/clangd", "--version"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        print("✓ clangd executes successfully:")
        print(result.stdout.strip())
    else:
        print("✗ clangd execution failed!")
        print("stdout:", result.stdout)
        print("stderr:", result.stderr)
        
        # Check for missing dependencies
        print("\n   Checking for missing dependencies...")
        ldd_result = subprocess.run([
            "podman", "exec", container_name,
            "ldd", "/opt/container-tools/bin/clangd"
        ], capture_output=True, text=True, check=False)
        
        if "not found" in ldd_result.stdout:
            print("   Missing shared libraries:")
            print(ldd_result.stdout)
        
        return False
    
    # 4. Check Neovim LSP configuration
    print("\n4. Checking Neovim LSP configuration...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "cat", "/root/.config/nvim/lua/lsp/clangd.lua"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        print("✓ LSP configuration found:")
        print(result.stdout)
    else:
        print("✗ LSP configuration not found!")
        return False
    
    # 5. Check if LSP config is loaded in init.lua
    print("\n5. Checking init.lua...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "grep", "-n", "clangd", "/root/.config/nvim/init.lua"
    ], capture_output=True, text=True, check=False)
    
    if result.returncode == 0:
        print("✓ clangd referenced in init.lua:")
        print(result.stdout.strip())
    else:
        print("✗ clangd not referenced in init.lua!")
        print("You may need to add: require('lsp.clangd')")
    
    # 6. Test Neovim LSP
    print("\n6. Testing Neovim LSP integration...")
    result = subprocess.run([
        "podman", "exec", container_name,
        "/tmp/nvim", "--headless", "-c", "lua print(vim.lsp.get_clients())", "-c", "qa"
    ], capture_output=True, text=True, check=False)
    
    print("Neovim LSP test output:")
    print("stdout:", result.stdout)
    print("stderr:", result.stderr)
    
    # 7. Create a simple test file and check LSP
    print("\n7. Creating test C++ file and checking LSP...")
    test_cpp_content = '''#include <iostream>
int main() {
    std::cout << "Hello World" << std::endl;
    return 0;
}'''
    
    # Write test file
    subprocess.run([
        "podman", "exec", container_name,
        "bash", "-c", f"echo '{test_cpp_content}' > /tmp/test.cpp"
    ], check=True)
    
    # Try to start LSP with the test file
    result = subprocess.run([
        "podman", "exec", container_name,
        "/tmp/nvim", "--headless", "/tmp/test.cpp", 
        "-c", "lua vim.defer_fn(function() print('LSP clients:', vim.inspect(vim.lsp.get_clients())) end, 1000)",
        "-c", "sleep 2", "-c", "qa"
    ], capture_output=True, text=True, check=False, timeout=10)
    
    print("LSP with test file:")
    print("stdout:", result.stdout)
    print("stderr:", result.stderr)
    
    print("\n" + "=" * 60)
    print("DEBUG COMPLETE")
    print("=" * 60)
    
    return True

def create_manual_test_script(container_name):
    """Create a script for manual testing inside the container."""
    script_content = '''#!/bin/bash
echo "Manual LSP Test Script"
echo "======================"

echo "1. Testing clangd directly:"
/opt/container-tools/bin/clangd --version

echo ""
echo "2. Creating test C++ file:"
cat > /tmp/lsp_test.cpp << 'EOF'
#include <iostream>
#include <vector>

int main() {
    std::vector<int> vec = {1, 2, 3};
    for (auto& item : vec) {
        std::cout << item << std::endl;
    }
    return 0;
}
EOF

echo "Test file created at /tmp/lsp_test.cpp"

echo ""
echo "3. To test LSP in Neovim:"
echo "   /tmp/nvim /tmp/lsp_test.cpp"
echo "   Then in Neovim:"
echo "   :LspInfo (to check LSP status)"
echo "   :LspLog (to see LSP logs)"
echo "   Place cursor on 'std::vector' and press 'K' for hover info"
echo "   Press 'gd' on a symbol to go to definition"

echo ""
echo "4. If LSP still doesn't work, check:"
echo "   :checkhealth lsp"
'''
    
    subprocess.run([
        "podman", "exec", container_name,
        "bash", "-c", f"echo '{script_content}' > /tmp/test_lsp.sh && chmod +x /tmp/test_lsp.sh"
    ], check=True)
    
    print("Created manual test script at /tmp/test_lsp.sh in container")
    print("Run it with: podman exec -it <container> /tmp/test_lsp.sh")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python3 debug_lsp_setup.py <container_name>")
        sys.exit(1)
    
    container_name = sys.argv[1]
    debug_container_lsp(container_name)
    create_manual_test_script(container_name)
