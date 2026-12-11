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


def compile_latex(source):
    executable = settings.PDFLATEX_COMMAND
    timeout = settings.PDFLATEX_TIMEOUT

    with tempfile.TemporaryDirectory(prefix="latex-compile-") as workdir:
        workdir_path = Path(workdir)
        source_path = workdir_path / "document.tex"
        source_path.write_text(source, encoding="utf-8")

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
        try:
            result = subprocess.run(
                command,
                cwd=workdir_path,
                capture_output=True,
                text=True,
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

        pdf_path = workdir_path / "document.pdf"
        if result.returncode != 0 or not pdf_path.is_file():
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            message = output.strip()[-4000:] or "LaTeX compilation failed."
            raise LatexCompilationError(message)

        return pdf_path.read_bytes()
