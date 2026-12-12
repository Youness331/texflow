import subprocess
import tempfile
from pathlib import Path

from django.conf import settings


class LatexEngineUnavailable(Exception):
    pass


class LatexCompilationError(Exception):
    def __init__(self, message):
        self.message = message
        super().__init__(message)


class LatexCompilationTimedOut(Exception):
    pass


def compile_latex(source, filename="document.tex", dependencies=None):
    executable = settings.PDFLATEX_COMMAND
    timeout = settings.PDFLATEX_TIMEOUT
    if (
        not filename
        or filename in {".", ".."}
        or Path(filename).name != filename
        or "\\" in filename
    ):
        raise LatexCompilationError("The main LaTeX file name is invalid.")

    with tempfile.TemporaryDirectory(prefix="latex-compile-") as workdir:
        workdir_path = Path(workdir)
        source_path = workdir_path / filename
        source_path.write_text(source, encoding="utf-8")
        for dependency_name, content in (dependencies or {}).items():
            if (
                Path(dependency_name).name != dependency_name
                or dependency_name in {"", ".", ".."}
                or "\\" in dependency_name
                or dependency_name == filename
            ):
                raise LatexCompilationError(
                    "A project dependency file name is invalid."
                )
            dependency_path = workdir_path / dependency_name
            if isinstance(content, bytes):
                dependency_path.write_bytes(content)
            else:
                dependency_path.write_text(content, encoding="utf-8")

        command = [
            executable,
            "-no-shell-escape",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            "-output-directory",
            str(workdir_path),
            source_path.name,
        ]
        with tempfile.TemporaryFile() as log_file:
            try:
                result = subprocess.run(
                    command,
                    cwd=workdir_path,
                    stdout=log_file,
                    stderr=subprocess.STDOUT,
                    timeout=timeout,
                    check=False,
                )
            except FileNotFoundError as error:
                raise LatexEngineUnavailable(
                    f"LaTeX compiler '{executable}' was not found."
                ) from error
            except subprocess.TimeoutExpired as error:
                raise LatexCompilationTimedOut(
                    f"LaTeX compilation exceeded the {timeout}-second time limit."
                ) from error

            pdf_path = workdir_path / f"{source_path.stem}.pdf"
            if result.returncode != 0 or not pdf_path.is_file():
                log_file.seek(max(0, log_file.tell() - 4000))
                output = log_file.read().decode("utf-8", errors="replace").strip()
                message = output or "LaTeX compilation failed."
                raise LatexCompilationError(message)

            return pdf_path.read_bytes()
