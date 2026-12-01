import { useRef, useState, type FormEvent } from "react";
import { api } from "./api";
import type { Project } from "./types";
import { Progress } from "./ui";

export function FootageIntake({ slug, onProject }: { slug: string; onProject: (p: Project) => void }) {
  const [progress, setProgress] = useState<number | null>(null);
  const [path, setPath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  async function send(file: File) {
    setError(null);
    setProgress(0);
    try {
      onProject(await api.uploadFootage(slug, file, setProgress));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setProgress(null);
    }
  }

  async function link(e: FormEvent) {
    e.preventDefault();
    if (!path.trim()) return;
    setError(null);
    try {
      onProject(await api.linkFootage(slug, path));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section className="intake">
      <div
        className={over ? "drop over" : "drop"}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          const f = e.dataTransfer.files[0];
          if (f) void send(f);
        }}
      >
        <h2 className="slate">Add the recording</h2>
        <p>Drop one video file here: MP4, MOV, MKV, WebM or MXF. One recording per project.</p>
        {progress != null ? (
          <div className="upload-progress">
            <Progress value={progress} />
            <span>Uploading, {Math.round(progress * 100)}%</span>
          </div>
        ) : (
          <button type="button" className="btn primary" onClick={() => input.current?.click()}>
            Choose a file
          </button>
        )}
        <input
          ref={input}
          id="footage-file"
          type="file"
          accept="video/*,.mxf,.mkv"
          hidden
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void send(f);
          }}
        />
      </div>
      <form className="link-form" onSubmit={link}>
        <label htmlFor="footage-path">
          Or use a file already on this Mac. The project links to it instead of copying it, which saves space on
          long recordings.
        </label>
        <div className="row">
          <input
            id="footage-path"
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="/Users/you/Movies/take-1.mov"
            spellCheck={false}
          />
          <button type="submit" className="btn" disabled={!path.trim()}>Link file</button>
        </div>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </section>
  );
}
