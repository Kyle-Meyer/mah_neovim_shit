#!/usr/bin/env python3
"""
Debug script to manually test compile_commands.json generation
"""

import os
import subprocess
import sys

def debug_compile_commands_generation(project_dir):
    """Debug the compile_commands.json generation process step by step."""
    
    print("=" * 60)
    print("DEBUGGING COMPILE_COMMANDS.JSON GENERATION")
    print("=" * 60)
    
    print(f"Project directory: {project_dir}")
    
    # Check for required files
    print("\n1. Checking for required files...")
    required_files = ["conanfile.py", "conanfile.txt", "CMakeLists.txt"]
    
    for file in required_files:
        file_path = os.path.join(project_dir, file)
        if os.path.exists(file_path):
            print(f"✓ Found: {file}")
        else:
            print(f"✗ Missing: {file}")
    
    # Create a temporary container to test the process manually
    temp_container = f"debug_compile_commands_{os.path.basename(project_dir)}"
    base_image = "rsi-env"  # Using your base image
    
    try:
        print(f"\n2. Creating temporary container with image: {base_image}")
        
        # Remove existing container
        subprocess.run(["podman", "rm", "-f", temp_container], 
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        
        # Create container
        result = subprocess.run([
            "podman", "run", "-d", "--name", temp_container,
            "-v", f"{project_dir}:/workspace:rw",
            "-w", "/workspace",
            base_image,
            "sleep", "600"
        ], capture_output=True, text=True)
        
        if result.returncode != 0:
            print(f"✗ Failed to create container: {result.stderr}")
            return False
        
        print(f"✓ Container created: {temp_container}")
        
        # Check what's available in the container
        print("\n3. Checking available tools in container...")
        
        tools_to_check = ["conan", "cmake", "gcc", "g++", "clang", "clangd"]
        
        for tool in tools_to_check:
            result = subprocess.run([
                "podman", "exec", temp_container,
                "which", tool
            ], capture_output=True, text=True)
            
            if result.returncode == 0:
                print(f"✓ {tool}: {result.stdout.strip()}")
                
                # Get version for key tools
                if tool in ["conan", "cmake"]:
                    version_result = subprocess.run([
                        "podman", "exec", temp_container,
                        tool, "--version"
                    ], capture_output=True, text=True)
                    if version_result.returncode == 0:
                        version_line = version_result.stdout.split('\n')[0]
                        print(f"    Version: {version_line}")
            else:
                print(f"✗ {tool}: not found")
        
        # Check conan profile
        print("\n4. Setting up Conan profile...")
        result = subprocess.run([
            "podman", "exec", temp_container,
            "conan", "profile", "detect", "--force"
        ], capture_output=True, text=True)
        
        if result.returncode == 0:
            print("✓ Conan profile created")
            print("Profile output:", result.stdout)
        else:
            print(f"✗ Conan profile creation failed: {result.stderr}")
        
        # Test conan install
        print("\n5. Testing Conan install...")
        result = subprocess.run([
            "podman", "exec", temp_container,
            "bash", "-c", "export CONAN_CMAKE_EXPORT_COMPILE_COMMANDS=ON && conan install . --build=missing -s build_type=Debug"
        ], capture_output=True, text=True)
        
        print(f"Conan install exit code: {result.returncode}")
        if result.stdout:
            print("Conan stdout:")
            print(result.stdout)
        if result.stderr:
            print("Conan stderr:")
            print(result.stderr)
        
        # Check what files were created
        print("\n6. Checking what files were created after conan install...")
        result = subprocess.run([
            "podman", "exec", temp_container,
            "find", "/workspace", "-name", "*.cmake", "-o", "-name", "CMakePresets.json", "-o", "-name", "conandata.yml"
        ], capture_output=True, text=True)
        
        if result.stdout:
            print("Files created by Conan:")
            for file in result.stdout.strip().split('\n'):
                if file:
                    print(f"  {file}")
        
        # Check for CMakePresets.json
        print("\n7. Checking for CMakePresets.json...")
        result = subprocess.run([
            "podman", "exec", temp_container,
            "test", "-f", "/workspace/CMakePresets.json"
        ])
        
        if result.returncode == 0:
            print("✓ CMakePresets.json found")
            
            # Show available presets
            result = subprocess.run([
                "podman", "exec", temp_container,
                "cmake", "--list-presets"
            ], capture_output=True, text=True)
            
            if result.returncode == 0:
                print("Available CMake presets:")
                print(result.stdout)
            else:
                print("Failed to list CMake presets")
        else:
            print("✗ CMakePresets.json not found")
        
        # Try manual CMake strategies
        print("\n8. Testing CMake configuration strategies...")
        
        strategies = [
            ("conan-debug preset", "cmake --preset conan-debug -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"),
            ("conan-release preset", "cmake --preset conan-release -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"),
            ("conan-default preset", "cmake --preset conan-default -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"),
            ("manual cmake", "mkdir -p build && cmake -B build -S . -DCMAKE_EXPORT_COMPILE_COMMANDS=ON -DCMAKE_BUILD_TYPE=Debug")
        ]
        
        for strategy_name, command in strategies:
            print(f"\nTrying {strategy_name}...")
            result = subprocess.run([
                "podman", "exec", temp_container,
                "bash", "-c", command
            ], capture_output=True, text=True)
            
            print(f"Exit code: {result.returncode}")
            if result.returncode == 0:
                print(f"✓ {strategy_name} succeeded!")
                
                # Look for compile_commands.json
                find_result = subprocess.run([
                    "podman", "exec", temp_container,
                    "find", "/workspace", "-name", "compile_commands.json", "-type", "f"
                ], capture_output=True, text=True)
                
                if find_result.stdout.strip():
                    print("Found compile_commands.json files:")
                    for file in find_result.stdout.strip().split('\n'):
                        if file:
                            print(f"  {file}")
                            
                            # Check file size
                            size_result = subprocess.run([
                                "podman", "exec", temp_container,
                                "wc", "-l", file
                            ], capture_output=True, text=True)
                            
                            if size_result.returncode == 0:
                                print(f"    Size: {size_result.stdout.strip()}")
                else:
                    print("  No compile_commands.json found")
                
                break
            else:
                print(f"✗ {strategy_name} failed")
                if result.stderr:
                    print(f"  Error: {result.stderr}")
        
        return True
        
    except Exception as e:
        print(f"Error during debugging: {e}")
        return False
    finally:
        # Clean up
        print(f"\n9. Cleaning up container {temp_container}...")
        subprocess.run(["podman", "rm", "-f", temp_container], 
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)

def main():
    if len(sys.argv) != 2:
        print("Usage: python3 debug_compile_commands.py <project_directory>")
        print("Example: python3 debug_compile_commands.py /path/to/your/project")
        sys.exit(1)
    
    project_dir = os.path.abspath(sys.argv[1])
    
    if not os.path.exists(project_dir):
        print(f"Project directory not found: {project_dir}")
        sys.exit(1)
    
    debug_compile_commands_generation(project_dir)

if __name__ == "__main__":
    main()
