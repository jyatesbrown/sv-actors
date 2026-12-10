FROM apify/actor-python:3.12

COPY --chown=myuser:myuser requirements.txt core.lock ./
COPY --chown=myuser:myuser _core ./_core

RUN python --version \
 && pip install --no-cache-dir -r requirements.txt \
 && pip install --no-cache-dir ./_core \
 && python -c "import importlib.metadata as m, pathlib; want = pathlib.Path('core.lock').read_text().split('==')[1].strip(); got = m.version('sv-core'); assert got == want, f'sv-core {got} != pinned {want}'" \
 && pip freeze

COPY --chown=myuser:myuser src ./src
COPY --chown=myuser:myuser README.md ./

RUN python -m compileall -q src/

CMD ["python", "-m", "src"]
