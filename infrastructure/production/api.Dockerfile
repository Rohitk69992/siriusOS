FROM postgres:18-bookworm@sha256:d010eedf02d9fddccef1645e12d6ea4154b2b412606e130bc2149740613fcbc0 AS tools
RUN set -eu; mkdir -p /tools/bin /tools/lib; \
    for cmd in pg_dump pg_restore psql; do \
        cp /usr/lib/postgresql/18/bin/$cmd /tools/bin; \
        ldd /tools/bin/$cmd | awk '/=> \// {print $3}' | xargs -I% cp -L % /tools/lib; \
    done

FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2 AS runtime
WORKDIR /opt/sirius/backend
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/sirius/backend
COPY infrastructure/production/requirements.lock /tmp/
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: -r /tmp/requirements.lock
COPY backend/app app
COPY backend/alembic alembic
COPY backend/alembic.ini backend/pyproject.toml infrastructure/production/entry.py ./
RUN chmod -R a+rX /opt/sirius
USER 10001:10001
ENTRYPOINT ["python","entry.py"]
CMD ["serve"]

FROM runtime AS operations
COPY --from=tools /tools /tools
ENV PATH=/tools/bin:$PATH LD_LIBRARY_PATH=/tools/lib
RUN pg_dump --version && pg_restore --version && psql --version
CMD ["status"]
