import os, tempfile
os.environ.setdefault("DB_PATH", os.path.join(tempfile.mkdtemp(), "t.db"))
