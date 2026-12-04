# Build the report. Needs pdflatex (texlive-latex-recommended is enough).
report.pdf: report.tex
	pdflatex -interaction=nonstopmode report.tex
	pdflatex -interaction=nonstopmode report.tex
clean:
	rm -f report.aux report.log report.out report.pdf
.PHONY: clean
