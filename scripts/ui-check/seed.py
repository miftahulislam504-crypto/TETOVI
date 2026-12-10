"""Makes the database the browser check uses: one project with a storyboard (the G1 dialogue script, 12 scenes, made
with the test fakes, so no language model is needed) and one empty draft. Prints the two project ids.

    python scripts/ui-check/seed.py /tmp/ui.sqlite3
    DATABASE_PATH=/tmp/ui.sqlite3 STORY_ENGINE=v2 uvicorn app.main:app --port 8000        (from apps/api)
    NEXT_PUBLIC_API_URL=http://localhost:8000 npx next dev -p 3000                        (from apps/web)
    python scripts/ui-check/phase14_check.py <the two ids>
"""
import sys, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api")); sys.path.insert(0, str(ROOT / "apps" / "api" / "tests"))
from app.database import connect, init_db
from app.repositories import projects as repo
from app.story_engine.analysis_job import run_analysis
from story_v2_fakes import TaggingLLM, character
db = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ui.sqlite3"); db.unlink(missing_ok=True); init_db(db); conn = connect(db)
SCRIPT = (ROOT / "apps" / "api" / "tests" / "fixtures" / "golden" / "g1_dialogue_script.bn.txt").read_text(encoding="utf-8")
CHARS = [character("rafi", "রাফি", "Rafi"), character("sir", "স্যার", "Sir", age_group="elder"), character("librarian", "গ্রন্থাগারিক", "Librarian")]
a = repo.create_project(conn, title="পড়ার প্রশ্ন", story_text=SCRIPT, language="bn", aspect_ratio="9:16")
job = repo.create_job(conn, a["id"], "analyze_story", status="queued")["id"]
run_analysis(db, job, a["id"], TaggingLLM(CHARS, location="library", time_of_day="afternoon"), 1, None, stream_interval=0, engine="v2")
b = repo.create_project(conn, title="Empty draft", story_text="A short story.", language="en", aspect_ratio="9:16")
print(a["id"], b["id"])
