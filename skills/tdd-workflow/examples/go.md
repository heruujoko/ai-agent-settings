### Go (Golang)
- **Pattern**: Table-driven tests are standard. Use `testify` for assertions if already in the repo.
- **Convention**: `service_test.go` in the same package or a separate `_test` package.

```go
func TestFeature(t *testing.T) {
    tests := []struct {
        name     string
        input    string
        expected string
        wantErr  bool
    }{
        {"Happy Path", "valid", "ok", false},
        {"Error Case", "", "", true},
    }
    for _, tt := range tests {
        t.Run(tt.name, func(t *testing.T) {
            got, err := DoSomething(tt.input)
            if (err != nil) != tt.wantErr {
                t.Errorf("DoSomething() error = %v, wantErr %v", err, tt.wantErr)
            }
            if got != tt.expected {
                t.Errorf("DoSomething() = %v, want %v", got, tt.expected)
            }
        })
    }
}
```
