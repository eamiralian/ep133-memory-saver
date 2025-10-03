import os
import sys
import shutil
import tempfile
import subprocess
from pydub import AudioSegment

def setup_ffmpeg():
    """Set up FFmpeg paths for both development and bundled environments"""
    if getattr(sys, 'frozen', False):
        # When running as bundled app
        app_path = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
        ffmpeg_path = os.path.join(app_path, "ffmpeg.exe")
        ffprobe_path = os.path.join(app_path, "ffprobe.exe")
        
        # Verify the bundled files exist
        if os.path.exists(ffmpeg_path):
            AudioSegment.converter = ffmpeg_path
            # Also set it in the environment so subprocesses can find it
            os.environ["PATH"] = app_path + os.pathsep + os.environ.get("PATH", "")
        else:
            # Fall back to PATH
            ffmpeg_system = shutil.which("ffmpeg")
            AudioSegment.converter = ffmpeg_system or "ffmpeg"
            
        if os.path.exists(ffprobe_path):
            AudioSegment.ffprobe = ffprobe_path
    else:
        # When running from source code - use system FFmpeg
        ffmpeg_system = shutil.which("ffmpeg")
        ffprobe_system = shutil.which("ffprobe")
        
        AudioSegment.converter = ffmpeg_system or "ffmpeg"
        AudioSegment.ffprobe = ffprobe_system or "ffprobe"
    
    # Verify FFmpeg works by checking version
    try:
        result = subprocess.run([AudioSegment.converter, "-version"], 
                              stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,
                              text=True, 
                              timeout=5)
    except Exception:
        # If FFmpeg test fails, try common locations as fallback
        for path in ["ffmpeg", "ffmpeg.exe", 
                   r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
                   r"C:\ffmpeg\bin\ffmpeg.exe"]:
            try:
                result = subprocess.run([path, "-version"], 
                                      stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE,
                                      text=True, 
                                      timeout=2)
                if result.returncode == 0:
                    AudioSegment.converter = path
                    break
            except:
                continue

# Set up FFmpeg
setup_ffmpeg()

# Hide console windows on Windows for FFmpeg processes
if sys.platform == "win32":
    # Store original functions
    original_popen = subprocess.Popen
    original_run = subprocess.run
    original_call = subprocess.call
    
    def silent_popen(*args, **kwargs):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        kwargs['startupinfo'] = startupinfo
        kwargs['stdout'] = subprocess.DEVNULL
        kwargs['stderr'] = subprocess.DEVNULL
        return original_popen(*args, **kwargs)
    
    def silent_run(*args, **kwargs):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        kwargs['startupinfo'] = startupinfo
        kwargs['stdout'] = subprocess.DEVNULL
        kwargs['stderr'] = subprocess.DEVNULL
        return original_run(*args, **kwargs)
    
    def silent_call(*args, **kwargs):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        kwargs['startupinfo'] = startupinfo
        kwargs['stdout'] = subprocess.DEVNULL
        kwargs['stderr'] = subprocess.DEVNULL
        return original_call(*args, **kwargs)
    
    # Override subprocess methods
    subprocess.Popen = silent_popen
    subprocess.run = silent_run
    subprocess.call = silent_call
    
    # Suppress FFmpeg output
    os.environ['FFREPORT'] = 'file=nul'
    os.environ['FFMPEG_HIDE_BANNER'] = '1'

def get_folder_structure_prefix(file_path, base_directory=None):
    """Generate a folder structure prefix from the file path"""
    if base_directory:
        try:
            # Get the base directory name itself
            base_dir_name = os.path.basename(os.path.normpath(base_directory))
            
            # Instead of calculating relative paths which can contain "..", 
            # generate an absolute path from the base directory
            file_dir = os.path.dirname(file_path)
            
            if file_dir == base_directory:
                # File is in the root directory - use just the base directory name
                folder_prefix = base_dir_name
            else:
                # File is in a subdirectory or different path
                # Get the full path and extract the parts we need
                
                # Split both paths and find the common parts
                base_parts = os.path.normpath(base_directory).split(os.sep)
                file_parts = os.path.normpath(file_dir).split(os.sep)
                
                # Find where they diverge
                common_length = 0
                for i in range(min(len(base_parts), len(file_parts))):
                    if base_parts[i].lower() == file_parts[i].lower():  # Case-insensitive comparison for Windows
                        common_length = i + 1
                    else:
                        break
                
                # Extract the unique parts of the file path
                unique_parts = file_parts[common_length:]
                
                # Start with the base directory name
                parts = [base_dir_name]
                
                # Add the unique parts of the file path
                if unique_parts:
                    parts.extend(unique_parts)
                
                # Join with dashes
                folder_prefix = '-'.join(parts)
            
            return folder_prefix + '-'
        except (ValueError, IndexError):
            # Fallback if path calculation fails
            pass
    
    # Fallback: use just the immediate parent directory
    parent_dir = os.path.basename(os.path.dirname(file_path))
    if parent_dir:
        return parent_dir + '-'
    return ""

def get_unique_filename(output_dir, filename):
    """Generate a unique filename if conflicts exist"""
    base_path = os.path.join(output_dir, filename)
    if not os.path.exists(base_path):
        return filename
    
    # Split filename and extension
    name, ext = os.path.splitext(filename)
    counter = 1
    
    # Keep incrementing until we find an available name
    while True:
        new_filename = f"{name}_{counter}{ext}"
        new_path = os.path.join(output_dir, new_filename)
        if not os.path.exists(new_path):
            return new_filename
        counter += 1

def convert(file_paths: list, channels: int, target_sample_rate: int, sample_width: int, output_dir: str, filename_prefix: str = "", use_folder_structure: bool = False, base_directory: str = None, progress_callback=None):
    if not file_paths:
        return [], 0, 0, []  # Return empty list, zero sizes, and empty errors
    
    converted_files = []
    failed_files = []  # Track files that failed with error messages
    processed_filenames = set()  # Track filenames we're planning to create
    total_files = len(file_paths)
    total_original_size = 0
    total_converted_size = 0
    
    for index, file_path in enumerate(file_paths):
        # Clean any quotes from the file path
        file_path = file_path.strip('"\'')
        file_path = os.path.abspath(file_path)
        if file_path.lower().endswith((".wav", ".mp3")):
            try:
                # Get original file size
                original_size = os.path.getsize(file_path)
                # Notify progress
                if progress_callback:
                    filename = os.path.basename(file_path)
                    progress_callback(index + 1, total_files, filename)
                
                # Load audio based on file type with robust loading for MP3
                if file_path.lower().endswith(".wav"):
                    audio = AudioSegment.from_wav(file_path)
                elif file_path.lower().endswith(".mp3"):
                    # COMPLETELY BYPASS PYDUB MP3 LOADING - Direct conversion approach
                    # Create a filename for the output WAV in the target directory
                    filename = os.path.basename(file_path)
                    
                    # Build the output filename
                    output_filename = filename.replace(".mp3", ".wav")
                    
                    # Add folder structure prefix if enabled
                    if use_folder_structure:
                        folder_prefix = get_folder_structure_prefix(file_path, base_directory)
                        if folder_prefix:
                            output_filename = folder_prefix + output_filename
                    
                    # Add custom prefix if provided
                    if filename_prefix:
                        output_filename = filename_prefix + output_filename
                    
                    # Only apply conflict resolution if there's actually a conflict
                    final_filename = output_filename
                    if final_filename in processed_filenames or os.path.exists(os.path.join(output_dir, final_filename)):
                        final_filename = get_unique_filename(output_dir, output_filename)
                    
                    # Track this filename to prevent future conflicts in this batch
                    processed_filenames.add(final_filename)
                    
                    output_path = os.path.join(output_dir, final_filename)
                    
                    # Use direct FFmpeg command to convert MP3 to WAV
                    try:
                        # Determine correct FFmpeg path - ensure it exists in bundled app
                        if getattr(sys, 'frozen', False):
                            # Running in PyInstaller bundle
                            app_path = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
                            ffmpeg_path = os.path.join(app_path, "ffmpeg.exe")
                            if not os.path.exists(ffmpeg_path):
                                # Fallback to PATH
                                ffmpeg_path = "ffmpeg"
                        else:
                            # Running from source
                            ffmpeg_path = "ffmpeg"
                        
                        # Use the correct sample format based on bit depth
                        bit_format = "pcm_s16le" if sample_width == 2 else "pcm_u8"
                        
                        cmd = [
                            ffmpeg_path,
                            "-y",  # Overwrite output files without asking
                            "-i", file_path,
                            "-acodec", bit_format,  # Use correct bit depth
                            "-ac", str(channels),    # Set channels
                            "-ar", str(target_sample_rate),  # Set sample rate
                            output_path
                        ]
                        
                        # Execute the command
                        result = subprocess.run(
                            cmd, 
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            text=True, 
                            timeout=60,  # Longer timeout for large files
                        )
                        
                        if result.returncode == 0 and os.path.exists(output_path):
                            # Add to converted files list
                            converted_files.append(final_filename)
                            
                            # Get file sizes for reporting
                            converted_size = os.path.getsize(output_path)
                            total_converted_size += converted_size
                            total_original_size += original_size
                            
                            # Skip the rest of the loop since we've handled this file completely
                            continue
                        else:
                            error_msg = f"Direct FFmpeg conversion failed: {result.stderr}"
                            failed_files.append(f"{filename}: {error_msg}")
                            continue
                    
                    except Exception as e:
                        error_msg = f"MP3 conversion error: {e}"
                        failed_files.append(f"{filename}: {error_msg}")
                        continue
                    
                    # We will never reach this point because of the continue statements above
                    # This is just a fallback in case something goes wrong with our logic
                    try:
                        # Fallback to standard pydub methods if somehow we get here
                        audio = AudioSegment.from_file(file_path, format="mp3")
                    except Exception as e:
                        print(f"✗ All MP3 loading methods failed for {os.path.basename(file_path)}: {e}")
                        raise
                else:
                    # Generic fallback for other formats
                    audio = AudioSegment.from_file(file_path)
                
                # Verify audio was loaded successfully
                if audio is None:
                    raise Exception("Audio loading returned None - file may be corrupted or unsupported format")
                
                # Additional validation - check if audio has content
                if len(audio) == 0:
                    raise Exception("Audio file appears to be empty or corrupted")
                audio = audio.set_frame_rate(target_sample_rate)
                audio = audio.set_sample_width(sample_width)
                audio = audio.set_channels(channels)

                filename = os.path.basename(file_path)
                
                # Build the output filename
                output_filename = filename
                
                # Add folder structure prefix if enabled
                if use_folder_structure:
                    folder_prefix = get_folder_structure_prefix(file_path, base_directory)
                    if folder_prefix:
                        output_filename = folder_prefix + output_filename
                
                # Add custom prefix if provided
                if filename_prefix:
                    output_filename = filename_prefix + output_filename
                
                # Only apply conflict resolution if there's actually a conflict
                final_filename = output_filename
                if final_filename in processed_filenames or os.path.exists(os.path.join(output_dir, final_filename)):
                    final_filename = get_unique_filename(output_dir, output_filename)
                
                # Track this filename to prevent future conflicts in this batch
                processed_filenames.add(final_filename)
                
                output_path = os.path.join(output_dir, final_filename)
                
                # For 8-bit WAVs through pydub, use direct FFmpeg command for better compatibility
                if sample_width == 1:  # 8-bit
                    # Create temporary file
                    with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_file:
                        temp_wav = tmp_file.name
                    
                    # First export to temp file
                    audio.export(temp_wav, format="wav")
                    
                    # Then convert with FFmpeg using compatible 8-bit format
                    if getattr(sys, 'frozen', False):
                        # Running in PyInstaller bundle
                        app_path = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
                        ffmpeg_path = os.path.join(app_path, "ffmpeg.exe")
                        if not os.path.exists(ffmpeg_path):
                            # Fallback to PATH
                            ffmpeg_path = "ffmpeg"
                    else:
                        # Running from source
                        ffmpeg_path = "ffmpeg"
                    
                    cmd = [
                        ffmpeg_path,
                        "-y",
                        "-i", temp_wav,
                        "-acodec", "pcm_u8",  # Use unsigned 8-bit PCM for better compatibility
                        "-ac", str(channels),
                        "-ar", str(target_sample_rate),
                        output_path
                    ]
                    
                    try:
                        subprocess.run(cmd, 
                                      stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE,
                                      text=True, 
                                      timeout=30)
                        # Remove temp file
                        os.unlink(temp_wav)
                    except Exception as e:
                        print(f"Warning: Failed to optimize 8-bit format: {e}")
                        # Fall back to direct export
                        if os.path.exists(temp_wav):
                            shutil.copy(temp_wav, output_path)
                            os.unlink(temp_wav)
                else:
                    # Regular 16-bit export - default pydub behavior
                    audio.export(output_path, format="wav")
                
                # Get converted file size
                converted_size = os.path.getsize(output_path)
                
                # Track sizes
                total_original_size += original_size
                total_converted_size += converted_size
                
                converted_files.append(final_filename)
                # Removed print statement to avoid console output
            except Exception as e:
                # Track detailed error information
                filename = os.path.basename(file_path)
                error_msg = str(e)
                failed_files.append(f"{filename}: {error_msg}")
                print(f"ERROR converting {filename}: {error_msg}")
                continue
    
    return converted_files, total_original_size, total_converted_size, failed_files
