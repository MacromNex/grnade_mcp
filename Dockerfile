FROM condaforge/miniforge3:24.11.3-2

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /app

# Single env (/app/env): MCP server, job scripts (run with sys.executable) and the gRNAde stack.
# CPU PyTorch + PyG wheels, matching the working local env (torch 2.1.0+cpu); no GPU needed.
RUN mamba create -y -p /app/env python=3.10 pip && mamba clean -afy
RUN /app/env/bin/pip install --no-cache-dir \
      torch==2.1.0 --index-url https://download.pytorch.org/whl/cpu
RUN /app/env/bin/pip install --no-cache-dir \
      torch-scatter==2.1.2 torch-sparse==0.6.18 torch-cluster==1.6.3 \
      -f https://data.pyg.org/whl/torch-2.1.0+cpu.html
# cpdb-protein has no wheel and needs gcc to build; the compiler is removed in the same layer.
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && /app/env/bin/pip install --no-cache-dir \
      torch==2.1.0 torch-geometric==2.7.0 numpy==1.26.4 fastmcp==2.14.1 mcp==1.25.0 pydantic-settings==2.12.0 \
      loguru==0.7.3 pandas==2.3.3 scipy==1.15.2 matplotlib==3.10.8 seaborn==0.13.2 scikit-learn \
      biopython biotite==1.2.0 MDAnalysis==2.9.0 pyyaml python-dotenv tqdm wandb==0.23.1 gdown \
      cpdb-protein==0.2.1 torchmetrics==1.8.2 einops==0.8.1 ml_collections==1.1.0 arnie==0.2.7 draw_rna \
    && apt-get purge -y gcc libc6-dev && apt-get autoremove -y && rm -rf /var/lib/apt/lists/*

# Official gRNAde source (imported from /app/repo/geometric-rna-design by the scripts), pinned commit.
# X3DNA (find_pair) ships as a tarball in the repo; EternaFold is not built (optional, unused by the MCP).
ARG GRNADE_COMMIT=2453b18778a1981ac25f314790e5395f1e9ab218
RUN for i in 1 2 3; do git clone https://github.com/chaitjo/geometric-rna-design /app/repo/geometric-rna-design && break || sleep 5; done \
    && cd /app/repo/geometric-rna-design && git checkout ${GRNADE_COMMIT} && rm -rf .git \
    && tar -xzf tools/x3dna-v2.4-linux-64bit.tar.gz -C tools/ && rm -f tools/*.tar.gz

# gRNAde + RibonanzaNet checkpoints from the authors' HF repo (chaitjo/gRNAde), pinned revision,
# placed where the scripts search: checkpoints/ribonanzanet/ and <MCP_ROOT>/models/.
ARG HF=https://huggingface.co/chaitjo/gRNAde/resolve/91491fc71584bf37fee8297781edf7df07b1d349
RUN C=/app/repo/geometric-rna-design/checkpoints && mkdir -p $C/ribonanzanet $C/ribonanzanet_sec_struct /app/models \
    && wget -q --tries=3 -O "$C/gRNAde_drop3d@0.75_maxlen@500.h5" "${HF}/gRNAde_drop3d@0.75_maxlen@500.h5" \
    && wget -q --tries=3 -O $C/ribonanzanet/ribonanzanet.pt ${HF}/ribonanzanet/ribonanzanet.pt \
    && wget -q --tries=3 -O $C/ribonanzanet_sec_struct/ribonanzanet_ss.pt ${HF}/ribonanzanet_sec_struct/ribonanzanet_ss.pt \
    && echo "d43454deaeec773644bfa52385b6fcc8264db256878fd9ca19ed8711ec62971c  $C/gRNAde_drop3d@0.75_maxlen@500.h5" | sha256sum -c - \
    && echo "c2aa45c14367863ece52d528d6c353ef40b66f7cb41539c19a042e87c7d3f215  $C/ribonanzanet/ribonanzanet.pt" | sha256sum -c - \
    && echo "626060952368affbf61b78b532d6166387094754b68bc0553da376f2d2b00d56  $C/ribonanzanet_sec_struct/ribonanzanet_ss.pt" | sha256sum -c - \
    && ln -s "$C/gRNAde_drop3d@0.75_maxlen@500.h5" /app/models/ \
    && ln -s $C/ribonanzanet/ribonanzanet.pt $C/ribonanzanet_sec_struct/ribonanzanet_ss.pt /app/models/

COPY --chmod=a+rX src/ ./src/
COPY --chmod=a+rX scripts/ ./scripts/
COPY --chmod=a+rX configs/ ./configs/
COPY --chmod=a+rX examples/ ./examples/

RUN mkdir -p /app/jobs /app/results /app/tmp /app/logs \
    && chmod a+rwx /app/jobs /app/results /app/tmp /app/logs

# The upstream src/constants.py reads these at import time (os.path.join on None fails otherwise).
ENV PROJECT_PATH=/app/repo/geometric-rna-design/ \
    DATA_PATH=/app/repo/geometric-rna-design/data/ \
    X3DNA=/app/repo/geometric-rna-design/tools/x3dna-v2.4 \
    ETERNAFOLD=/app/repo/geometric-rna-design/tools/EternaFold \
    WANDB_MODE=disabled \
    HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    GRNADE_OUTPUT_ROOTS=/ \
    GRNADE_MODELS_DIR=/app/models \
    PATH=/app/env/bin:/app/repo/geometric-rna-design/tools/x3dna-v2.4/bin:$PATH
ENTRYPOINT []
CMD ["/app/env/bin/python", "src/server.py"]
