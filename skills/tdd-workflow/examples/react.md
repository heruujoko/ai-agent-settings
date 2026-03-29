### React (JS/TS)
- **Pattern**: Use `Vitest` or `Jest` with `React Testing Library`.
- **Convention**: `Component.test.tsx` co-located with the component.

```tsx
import { render, screen, fireEvent } from '@testing-library/react';
import MyComponent from './MyComponent';

test('renders correctly and handles interaction', () => {
  render(<MyComponent />);
  const input = screen.getByRole('textbox');
  fireEvent.change(input, { target: { value: 'test' } });
  expect(screen.getByText(/test/i)).toBeInTheDocument();
});
```
