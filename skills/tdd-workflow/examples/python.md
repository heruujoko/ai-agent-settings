### Python
- **Pattern**: Use `pytest`. Use `pytest.mark.parametrize` for multiple scenarios.
- **Convention**: `test_*.py` files.

```python
import pytest

@pytest.mark.parametrize("input_val, expected", [
    ("valid", "ok"),
    ("edge", "limit"),
])
def test_feature_happy_path(input_val, expected):
    assert do_something(input_val) == expected

def test_feature_error():
    with pytest.raises(ValueError):
        do_something(None)
```
