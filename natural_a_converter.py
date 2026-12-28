#!/usr/bin/env python3
"""Natural A folder converter

Converts your music to 432 Hz natural A by slowing it down just a bit.

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY
WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A
PARTICULAR PURPOSE. See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with
this program. If not, see <https://www.gnu.org/licenses/>.

S.D.G.
"""

# --Modules--
import os
from os import path as op
from pathlib import Path
from queue import Queue
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import mutagen  # Tag handling
from mutagen import id3, mp4
import pydub  # Audio processing


# --Absolute variables--
NATURAL_A = 432
STANDARD_A = 440  # Pitch change factor

# The ID3 tag to mark the natural tuned files with
NATURAL_TUNING_TAG = id3.COMM(encoding=0, text="432 Hz", lang="eng", desc="Tuning")
NATURAL_TUNING_TAG_KEY = NATURAL_TUNING_TAG.HashKey
MP4_TUNING_KEY = "----:com.apple.iTunes:Tuning"

INFOLDER_DEF = os.getcwd()  # Default input folder

# Default output folder (subfolder of input folder)
OUTFOLDER_DEF = "pitch_converted"

# Can we handle codecs other than WAV (becomes a str or None)?
CODEC_HANDLER = shutil.which("ffmpeg") or shutil.which("avconv")

# Accepted audio formats
FORMATS = (
    (".wav"),
    (".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac"),
    )[bool(CODEC_HANDLER)]

FOLDERPROGRESS_LEN = 100  # Length of folder progress bar

TK_TIMER_WAIT = 100  # How long to set Tk after timers for

GUI_PAD = 5  # How much to pad widgets


class MainWindow(tk.Tk):
    """Main converter window"""

    def __init__(self):
        """Main converter window"""
        super().__init__()

        # --Variables that the GUI will use--
        # Variable for input folder path
        self.__indir = tk.StringVar(self, value=INFOLDER_DEF)
        # Variable for output folder path
        self.__outdir = tk.StringVar(self)
        # Variable for conversion mode
        self.__convert_to_standard = tk.BooleanVar(self, value=False)
        # The status display
        self.__status = tk.StringVar(self, value="Ready.")

        # Status and folder progress queues for thread safety
        self.status_updates = Queue()
        self.folderprogress_updates = Queue()

        self.converter = None
        self.build()

        # Start the status and folder progress ticking loop
        self.status_tick()

        # Check if we have FFmpeg
        if not CODEC_HANDLER:
            messagebox.showwarning(
                "FFmpeg not found",
                "The system did not find FFmpeg (or the LibAV equivalent) " +
                "on PATH. Program will only convert WAV files."
                )
        self.mainloop()

    @property
    def indir(self) -> Path:
        """The input directory setting"""
        return Path(op.abspath(self.__indir.get()))

    @indir.setter
    def indir(self, new: str | Path):
        """The input directory setting"""
        self.__indir.set(op.abspath(new))

    @property
    def outdir(self) -> Path:
        """The output directory setting"""
        return Path(op.abspath(self.__outdir.get()))

    @outdir.setter
    def outdir(self, new: str | Path):
        """The output directory setting"""
        self.__outdir.set(op.abspath(new))

    def build(self):
        """Construct the GUI"""

        self.title("Natural A Music Converter")
        self.lockable_widgets = []  # Widgets to lock out during conversion

        # Master frame
        self.frame = ttk.Frame(self)
        self.frame.grid(sticky=tk.NSEW, padx=GUI_PAD, pady=GUI_PAD)
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        # --Subframe with entry fields for folders, and buttons to browse--
        self.folder_sel_frame = ttk.Frame(self.frame)
        self.folder_sel_frame.grid(row=0, column=0, columnspan=2, sticky=tk.NSEW)

        # Infolder selector

        ttk.Label(self.folder_sel_frame, text="In folder:", anchor=tk.E).grid(
            row=0,
            column=0,
            sticky=tk.NSEW,
            padx=(GUI_PAD, GUI_PAD / 2),
            pady=GUI_PAD,
            )

        self.indir_entry = ttk.Entry(self.folder_sel_frame, textvariable=self.__indir)
        self.indir_entry.grid(row=0, column=1, sticky=tk.NSEW, padx=GUI_PAD / 2, pady=GUI_PAD)

        self.indir_browse_bttn = ttk.Button(self.folder_sel_frame, text="Browse", command=self.browse_indir)
        self.indir_browse_bttn.grid(row=0, column=2, sticky=tk.NSEW, padx=GUI_PAD / 2, pady=GUI_PAD)
        self.lockable_widgets.append(self.indir_browse_bttn)

        self.recursive = tk.BooleanVar(self)
        self.recursive_checkbttn = ttk.Checkbutton(self.folder_sel_frame, text="Recursive", variable=self.recursive)
        self.recursive_checkbttn.grid(row=0, column=3, sticky=tk.NSEW, padx=(GUI_PAD / 2, GUI_PAD), pady=GUI_PAD)
        self.lockable_widgets.append(self.recursive_checkbttn)

        # Outfolder selector
        self.outdir_to_default()

        ttk.Label(self.folder_sel_frame, text="Out folder:", anchor=tk.E).grid(
            row=1,
            column=0,
            sticky=tk.NSEW,
            padx=(GUI_PAD, GUI_PAD / 2),
            pady=GUI_PAD,
            )

        self.outdir_entry = ttk.Entry(self.folder_sel_frame, textvariable=self.__outdir)
        self.outdir_entry.grid(row=1, column=1, sticky=tk.NSEW, padx=GUI_PAD / 2, pady=GUI_PAD)

        self.outdir_browse_bttn = ttk.Button(self.folder_sel_frame, text="Browse", command=self.browse_outdir)
        self.outdir_browse_bttn.grid(row=1, column=2, sticky=tk.NSEW, padx=GUI_PAD / 2, pady=GUI_PAD)
        self.lockable_widgets.append(self.outdir_browse_bttn)

        self.outdir_default_bttn = ttk.Button(self.folder_sel_frame, text="Default", command=self.outdir_to_default)
        self.outdir_default_bttn.grid(row=1, column=3, sticky=tk.NSEW, padx=GUI_PAD / 2, pady=GUI_PAD)
        self.lockable_widgets.append(self.outdir_default_bttn)

        self.folder_sel_frame.columnconfigure(1, weight=1)  # Set center column (the one with the fields) to expand sideways)

        # --Progress bars--
        self.folderprogress = ttk.Progressbar(self.frame, orient=tk.HORIZONTAL, length=FOLDERPROGRESS_LEN, mode="determinate")
        self.folderprogress.grid(row=1, column=0, columnspan=2, sticky=tk.EW, padx=GUI_PAD, pady=(GUI_PAD, 0))

        self.fileprogress = ttk.Progressbar(self.frame, orient=tk.HORIZONTAL, length=3, mode="indeterminate")
        self.fileprogress.grid(row=2, column=0, columnspan=2, sticky=tk.EW, padx=GUI_PAD, pady=(0, GUI_PAD))

        # --Conversion mode select--
        r1 = ttk.Radiobutton(self.frame, text="To Natural A", value=False, variable=self.__convert_to_standard)
        r1.grid(row=4, column=0, sticky=tk.NSEW, padx=GUI_PAD, pady=GUI_PAD)
        r2 = ttk.Radiobutton(self.frame, text="To Standard A", value=True, variable=self.__convert_to_standard)
        r2.grid(row=4, column=1, sticky=tk.NSEW, padx=GUI_PAD, pady=GUI_PAD)
        self.lockable_widgets += [r1, r2]
        

        # --Status display--
        ttk.Label(self.frame, textvariable=self.__status).grid(row=3, column=0, columnspan=2, padx=GUI_PAD, pady=GUI_PAD)

        # --Convert button--
        self.convert_bttn = ttk.Button(self.frame)  # , text = "Convert", command = self.start_conversion)
        self.convert_bttn_modeset(True)
        self.convert_bttn.grid(row=5, column=0, columnspan=2, sticky=tk.NSEW, padx=GUI_PAD, pady=GUI_PAD)

        # --Expansion rules--
        self.frame.columnconfigure(0, weight=1)
        self.frame.columnconfigure(1, weight=1)
        self.frame.rowconfigure(4, weight=1)
        self.frame.rowconfigure(5, weight=1)

        # Lock built size as minimum
        self.update()
        self.minsize(self.winfo_width(), self.winfo_height())

    def convert_bttn_modeset(self, mode: bool):
        """Set what the convert button does

        Args:
            mode (bool): True is Convert, False is Cancel."""

        if mode:
            self.convert_bttn["text"] = "Convert"
            self.convert_bttn["command"] = self.start_conversion
        else:
            self.convert_bttn["text"] = "Cancel"
            self.convert_bttn["command"] = self.cancel_conversion

    def outdir_to_default(self):
        """Default the output folder to a subdirectory of the input folder"""
        self.outdir = op.join(self.indir, OUTFOLDER_DEF)
    
    def deepest_valid_path(self, path: str | Path) -> Path:
        """Filter off invalid branches of a file path"""
        path = Path(path).absolute()
        while not path.exists():
            path = path.parent
        return path

    def browse_indir(self):
        """Browse for input folder"""
        
        folder = filedialog.askdirectory(title="Browse for input directory", initialdir=self.deepest_valid_path(self.indir))
        if folder:
            self.indir = folder

    def browse_outdir(self):
        """Browse for output folder"""
        folder = filedialog.askdirectory(title="Browse for output directory", initialdir=self.deepest_valid_path(self.outdir))
        if folder:
            self.outdir = folder

    def status_tick(self):
        """Constantly update the status display and progress bar with an after timer"""

        # Allow for no updates
        stat_val = None
        fp_val = None

        # Clear backlog of updates
        while not self.status_updates.empty():
            stat_val = self.status_updates.get()

        while not self.folderprogress_updates.empty():
            fp_val = self.folderprogress_updates.get()

        # Do the updates
        if stat_val is not None:
            self.__status.set(stat_val)

        if fp_val is not None:
            # TODO: Shouldn't this be a variable?
            self.folderprogress["value"] = fp_val

        # Continue the loop
        self.after(TK_TIMER_WAIT, self.status_tick)

    def start_conversion(self):
        """Start the conversion process"""
        # Verify folders
        if not (self.verify_indir() and self.verify_outdir()):
            return

        # Get rid of old conversion thread
        if self.converter:
            self.converter.join()

        # Configure the GUI for conversion status
        self.set_enabled(False)
        self.convert_bttn_modeset(False)
        self.fileprogress.start()

        # Start the new thread
        self.converter = FileConverter(self, self.indir, self.outdir, self.recursive.get(), self.__convert_to_standard.get())
        self.converter.start()

        # Wait for it to finish, then reconfigure the GUI
        self.wait_for_conversion_then_outro()

    def cancel_conversion(self):
        """Cancel conversion"""
        try:
            self.converter.cancel = True
        except AttributeError:
            print("Converter object does not exist, cannot cancel.")
            return
        self.convert_bttn["text"] = "Cancelling..."

    def wait_for_conversion_then_outro(self):
        """Tick until the converter is done, then re-enable the GUI"""
        if self.converter.is_alive():
            self.after(TK_TIMER_WAIT, self.wait_for_conversion_then_outro)
            return

        self.fileprogress.stop()

        # Give info from the conversion thread memory
        if self.converter.cancel:
            messagebox.showinfo("Operation cancelled", "You cancelled the operation.")
        elif not self.converter.files:
            messagebox.showerror("No files found", "No supported formats at the input location.")
        elif len(self.converter.files) == self.converter.skips:
            messagebox.showerror("All files already converted", "All found files already existed at the output location or were tagged as converted.")
        elif self.converter.skips:
            messagebox.showwarning("Some files already converted", f"{self.converter.skips:,} found files  already existed at the output location or were tagged as converted.")
        if self.converter.fails:
            messagebox.showerror("Completed with errors", f"{self.converter.fails:,} files failed to convert. See console output for more info.")
        if self.converter.completions:
            messagebox.showinfo("Operation completed", f"Conversion of {self.converter.completions:,} files finished successfully.")

        self.status_updates.put("Ready.")
        self.set_enabled(True)
        self.convert_bttn_modeset(True)

    def set_enabled(self, val: bool):
        """Set able of all lockable buttons

        Args:
            val (bool): True is enable, False is disable."""

        val = (tk.DISABLED, tk.NORMAL)[val]
        for button in self.lockable_widgets:
            button["state"] = val

    def verify_indir(self):
        """Verify the indir"""
        if self.indir == self.outdir:
            messagebox.showerror("Input directory invalid", "Input and output directories must be different.")
            return False
        if not self.indir.is_dir():
            messagebox.showerror("Input directory invalid", "Input directory does not exist.")
            return False
        if not os.access(self.indir, os.R_OK):
            messagebox.showerror("Permissions error", "Input directory is not readable to this user.")
            return False

        return True

    def verify_outdir(self):
        """Verify the out folder"""

        if self.indir == self.outdir:
            messagebox.showerror("Output directory invalid", "Input and output directories must be different.")
            return False

        # The output folder may not exist
        if not self.outdir.is_dir():
            # If it doesn't, we must create it
            if messagebox.askyesno("Output folder nonexistent", "The selected output folder does not exist. Create?"):
                try:
                    os.makedirs(self.outdir)
                    return True
                except PermissionError:
                    messagebox.showerror("Permissions error", f"Could not create `{self.outdir}` due to permissions error.")
                    self.outdir_to_default()
                    return False

            # If the user refuses to create it, we cannot continue
            else:
                print("Output folder did not exist, auto-creation was declined by user.")
                return False

        # The folder already exists, but we cannot write to it
        if not os.access(self.outdir, os.W_OK):
            messagebox.showerror("Permissions error", "Output directory is not writeable to this user.")
            return False

        return True


def read_tags(filename: Path):
    """Raw AAC has no Mutagen tag writer, so handle its ID3 prefix directly."""
    if filename.suffix.lower() == ".aac":
        try:
            return id3.ID3(filename)
        except id3.ID3NoHeaderError:
            return id3.ID3()
    audio = mutagen.File(filename)
    if audio.tags is None:
        audio.add_tags()
    return audio.tags


def tuning_marker(tags):
    """Return the key and the value used for a 432 Hz marker in this container."""
    if isinstance(tags, id3.ID3):
        return NATURAL_TUNING_TAG_KEY, NATURAL_TUNING_TAG
    if isinstance(tags, mp4.MP4Tags):
        return MP4_TUNING_KEY, [mp4.MP4FreeForm(b"432 Hz")]
    # FLAC and Ogg Vorbis use Vorbis comments.
    return "TUNING", ["432 Hz"]


class FileConverter(threading.Thread):
    """Convert a list of files to the outdir, and update the gui"""

    def __init__(self, gui: MainWindow, indir: Path, outdir: Path, recursive: bool, to_standard: bool):
        """Convert a list of files to the outdir, and update the gui.

        Args:
            gui (MainWindow): The parent GUI.
            indir (Path): The input directory.
            outdir (Path): The output directory.
            recursive (bool): Whether to search subfolders.
            to_standard (bool): Reverse the conversion direction?"""

        super().__init__(daemon=True)
        self.gui = gui
        self.indir = indir
        self.outdir = outdir
        self.recursive = recursive
        self.to_standard = to_standard
        self.ratio = NATURAL_A / STANDARD_A
        if self.to_standard:
            self.ratio **= -1

        self.cancel = False
        self.fails = 0
        self.skips = 0
        self.completions = 0
        self.files = []

    def run(self):
        """Thread code"""
        self.gui.status_updates.put("Searching for files...")

        # Get files
        self.files = []
        # Scan for all files and folders, optionally digging recursively
        for fp in self.indir.glob("*" + "*" * self.recursive, recurse_symlinks=True):
            # If the scanned item is a file, the suffix is a valid format, and it is not already in the output directory
            if fp.is_file() and fp.suffix.lower() in FORMATS and not fp.is_relative_to(self.outdir):
                self.files.append(fp)

        print(f"Found {len(self.files):,} total files.")

        # Convert all found files
        for i, inname in enumerate(self.files):
            if self.cancel:
                break

            # Get just the base filename for debug
            name = op.basename(inname)

            # Use the relative location of the input file within the input directory
            # for its new relative location in the output directory
            outname = self.outdir / inname.relative_to(self.indir)
            if op.exists(outname):
                print(outname, "exists. Skipping.")
                self.skips += 1
                continue

            # Exact outdir per file to preserve recursive structure
            file_outdir = op.dirname(outname)
            try:
                os.makedirs(file_outdir, exist_ok=True)
                self.convert_file(inname, outname, name)
            except Exception as e:
                print(f"Error when converting `{inname}`: {repr(e)}")
                self.fails += 1
                if op.exists(outname):
                    os.remove(outname)
            self.gui.folderprogress_updates.put((i + 1) / len(self.files) * FOLDERPROGRESS_LEN)

    def convert_file(self, inname: Path, outname: Path, debugname: str="file"):
        """Convert one file

        Args:
            inname (Path): The full path to the input file.
            outname (Path): The full path to the output file.
            debugname (str): What to call the file in the GUI.
                Defaults to "file".
        """

        if self.cancel:
            return
        self.gui.status_updates.put(f"Loading `{debugname}`...")
        music = pydub.AudioSegment.from_file(inname)
        tags = read_tags(inname)
        key, marker = tuning_marker(tags)
        already_natural = tags.get(key) == marker
        
        # Does nothing if the tag is missing, but we are converting to standard
        if already_natural and not self.to_standard:
            print(f"Tags of `{inname}` say it is already converted.")
            self.skips += 1
            return

        if self.cancel:
            return
        self.gui.status_updates.put(f"Changing speed of `{debugname}`...")
        music.frame_rate *= self.ratio

        if self.cancel:
            return
        self.gui.status_updates.put(f"Exporting `{debugname}`...")
        extension = outname.suffix[1:].lower()
        muxer = {"m4a": "ipod", "aac": "adts"}.get(extension, extension)
        music.export(outname, format=muxer).close()

        self.gui.status_updates.put(f"Setting tags of `{debugname}`...")
        if self.to_standard and already_natural:
            del tags[key]
        elif not self.to_standard:
            tags[key] = marker

        if extension == "aac":
            tags.save(outname)
        else:
            output = mutagen.File(outname)
            if output.tags is None:
                output.add_tags()
            output.tags.clear()
            output.tags.update(tags)
            output.save()

        # Converting the file is finished
        self.completions += 1


mw = MainWindow()
