.PHONY: test evaluate

test:
	python3 -m unittest discover -s tests -v

evaluate:
	python3 -m modeling.evaluate
