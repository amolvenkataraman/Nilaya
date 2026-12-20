"""The ONNX Runtime session every Photos model runs in (objects: photos/AI/dfine.py, faces: photos/AI/faces.py)."""


def session(path, threads):
    """A CPU session capped at `threads` cores: one AI worker runs every model (deploy/nilaya.sh)."""
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, int(threads))
    opts.inter_op_num_threads = 1
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    opts.log_severity_level = 3  # errors only
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
