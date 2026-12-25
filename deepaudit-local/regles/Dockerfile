ARG BASE=ghcr.io/lintsinghua/deepaudit-sandbox:latest
FROM ${BASE} AS osv
USER root
COPY osv /osv/
COPY filtrer_osv.py /filtrer_osv.py
RUN python /filtrer_osv.py /osv /opt/osv && chmod -R a+rX /opt/osv

FROM ${BASE}
USER root
COPY sources /tmp/regles/
COPY perso /tmp/regles/perso/
COPY trier.py /tmp/trier.py
RUN python /tmp/trier.py /tmp/regles /opt/rules/semgrep && rm -rf /tmp/regles /tmp/trier.py && chmod -R a+rX /opt/rules
COPY --from=osv /opt/osv /opt/osv/
ENV OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY=/opt/osv
USER sandbox
