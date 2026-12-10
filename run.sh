# create a virtual environment and install dependencies
python3 -m venv .venv

# activate the virtual environment
source .venv/bin/activate

# install the required dependencies
pip install -r requirements.txt


# Start the server (one worker only)
uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1

# Run the tests (in a second terminal, same venv)
python tests/replay.py tests/night0.json     # Night 0, expect 7/7
python tests/test_pipeline.py                # all lines should say PASS
python tests/test_compiler.py                # rule-text phrasings

# running server instead of in-process, add the URL:
python tests/replay.py tests/night0.json http://localhost:8000

# Run the main script
python main.py
uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1