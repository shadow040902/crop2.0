import cv2
import sys
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox
import os
import time
import subprocess
import threading

current_roi = [0, 0, 0, 0]
segments = []
current_start = None
video_path = None
cap = None
output_folder = None
roi_txt_path = None
video_name = None
playing = True
frame = None
fps = None

def choose_video_file():
    root = tk.Tk()
    root.withdraw()
    file_path = filedialog.askopenfilename(
        title="Select video to crop LSF",
        filetypes=[("Video files", "*.mp4 *.avi *.mov *.mkv *.wmv"), ("All files", "*.*")]
    )
    return file_path if file_path else None

def draw_roi_and_time(img):
    x, y, w, h = current_roi
    color = (0, 255, 0) if w > 0 and h > 0 else (0, 0, 255)
    cv2.rectangle(img, (x, y), (x + w, y + h), color, 2)

    text = f"ROI: {x} {y} {w} {h}"
    cv2.putText(img, text, (x, y - 10 if y > 20 else y + 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2, cv2.LINE_AA)

    cv2.putText(img,
                "Drag mouse to select LSF area - Enter/Space: Save & crop segment - Esc: Exit program",
                (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2, cv2.LINE_AA)

    current_sec = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
    total_sec = cap.get(cv2.CAP_PROP_FRAME_COUNT) / fps if fps > 0 else 0

    time_text = f"Current: {time.strftime('%H:%M:%S', time.gmtime(current_sec))} / Total: {time.strftime('%H:%M:%S', time.gmtime(total_sec))}"

    text_size = cv2.getTextSize(time_text, cv2.FONT_HERSHEY_SIMPLEX, 1.0, 2)[0]
    text_x = (img.shape[1] - text_size[0]) // 2
    text_y = img.shape[0] - 80

    cv2.putText(img, time_text, (text_x-2, text_y-2), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(img, time_text, (text_x+2, text_y+2), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 0), 5, cv2.LINE_AA)
    cv2.putText(img, time_text, (text_x, text_y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 3, cv2.LINE_AA)

def mouse_callback(event, x, y, flags, param):
    global current_roi, current_start
    if frame is None:
        return

    img = frame.copy()

    if event == cv2.EVENT_LBUTTONDOWN:
        current_roi[0] = x
        current_roi[1] = y
        current_roi[2] = 0
        current_roi[3] = 0
        if current_start is None:
            current_start = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
            print(f"Started segment at: {time.strftime('%H:%M:%S', time.gmtime(current_start))}")

    elif event == cv2.EVENT_MOUSEMOVE and flags & cv2.EVENT_FLAG_LBUTTON:
        current_roi[2] = x - current_roi[0]
        current_roi[3] = y - current_roi[1]
        draw_roi_and_time(img)
        cv2.imshow("Video - Crop LSF", img)

    elif event == cv2.EVENT_LBUTTONUP:
        current_roi[2] = x - current_roi[0]
        current_roi[3] = y - current_roi[1]
        if current_roi[2] < 0:
            current_roi[0] += current_roi[2]
            current_roi[2] = abs(current_roi[2])
        if current_roi[3] < 0:
            current_roi[1] += current_roi[3]
            current_roi[3] = abs(current_roi[3])
        draw_roi_and_time(img)
        cv2.imshow("Video - Crop LSF", img)

def end_segment():
    global current_start
    if current_start is None:
        print("No area selected yet!")
        return

    end_time = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
    x, y, w, h = current_roi
    x = max(0, x)
    y = max(0, y)
    w = max(10, min(w, int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) - x))
    h = max(10, min(h, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) - y))

    if w < 10 or h < 10:
        print("Selected area too small (<10x10) → canceled")
    else:
        segments.append({
            'start_sec': current_start,
            'end_sec': end_time,
            'roi': (x, y, w, h)
        })
        print(f"Saved segment: {time.strftime('%H:%M:%S', time.gmtime(current_start))} → {time.strftime('%H:%M:%S', time.gmtime(end_time))}")
        save_segments_to_txt()
        crop_segment(segments[-1])

    current_start = None
    current_roi[:] = [0, 0, 0, 0]

def save_segments_to_txt():
    with open(roi_txt_path, 'w', encoding='utf-8') as f:
        f.write("List of cropped LSF segments:\n")
        f.write("Format: Start (hh:mm:ss) - End (hh:mm:ss) | ROI: x y w h\n")
        f.write("-" * 60 + "\n")
        for seg in segments:
            start_hms = time.strftime('%H:%M:%S', time.gmtime(seg['start_sec']))
            end_hms = time.strftime('%H:%M:%S', time.gmtime(seg['end_sec']))
            x, y, w, h = seg['roi']
            f.write(f"{start_hms} - {end_hms} | ROI: {x} {y} {w} {h}\n")
    print(f"Updated txt file: {roi_txt_path}")

def crop_segment(seg):
    start_hms = time.strftime('%H.%M.%S', time.gmtime(seg['start_sec']))
    end_hms = time.strftime('%H.%M.%S', time.gmtime(seg['end_sec']))
    output_path = os.path.join(output_folder, f"{video_name}_segment_{start_hms}-{end_hms}.mp4")

    cmd = [
        "ffmpeg", "-y",
        "-i", video_path,
        "-ss", str(seg['start_sec']),
        "-to", str(seg['end_sec']),
        "-vf", f"crop={seg['roi'][2]}:{seg['roi'][3]}:{seg['roi'][0]}:{seg['roi'][1]}",
        "-c:v", "libx264", "-preset", "fast", "-crf", "23",
        "-c:a", "aac",
        output_path
    ]

    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"Cropped and saved: {output_path}")
    except Exception as e:
        print(f"FFmpeg crop error: {e}")

def exit_program():
    global playing
    playing = False
    if cap is not None:
        cap.release()
    cv2.destroyAllWindows()
    print("\nProgram exited (Esc pressed)")
    print(f"Total {len(segments)} segments cropped.")
    sys.exit(0)

def play_video():
    global frame, playing
    window_name = "Video - Crop LSF"
    cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(window_name, 1280, 720)
    cv2.setMouseCallback(window_name, mouse_callback)

    while playing and cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        img = frame.copy()
        draw_roi_and_time(img)
        cv2.imshow(window_name, img)

        key = cv2.waitKey(33) & 0xFF
        if key == 13 or key == 32:
            end_segment()
        elif key == 27:
            exit_program()

    cv2.destroyAllWindows()

if __name__ == "__main__":
    print("=== LSF VIDEO CROP TOOL ===\n")
    print("Instructions:")
    print("1. Select your video")
    print("2. Drag mouse to select LSF area (timing starts automatically)")
    print("3. Press Enter or Space to save & crop segment")
    print("4. Repeat for other segments")
    print("5. Press Esc to exit program\n")
    print("Video time is shown in the center-bottom of the window.\n")

    video_path = choose_video_file()
    if not video_path:
        print("No video selected → exit.")
        sys.exit(0)

    print(f"Input video: {video_path}")

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        print("Cannot open video!")
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS)
    video_name = os.path.splitext(os.path.basename(video_path))[0]

    root = tk.Tk()
    root.withdraw()
    folder_name = simpledialog.askstring("Output Folder Name",
                                         "Enter output folder name (default = video name):",
                                         initialvalue=video_name)
    root.destroy()

    output_folder = folder_name.strip() if folder_name and folder_name.strip() else video_name
    os.makedirs(output_folder, exist_ok=True)
    roi_txt_path = os.path.join(output_folder, "lsf_segments.txt")

    playing = True
    video_thread = threading.Thread(target=play_video, daemon=True)
    video_thread.start()

    while playing:
        time.sleep(1)

    if cap is not None:
        cap.release()
    print("Program closed.")