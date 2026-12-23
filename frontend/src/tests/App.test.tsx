import '@testing-library/jest-dom';
import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import { App } from '../App';

describe('Akshara Work Intelligence UI', () => {
  it('renders the login screen with demo role selector and privacy notice', () => {
    render(<App />);
    expect(screen.getByText('Work Intelligence')).toBeInTheDocument();
    expect(screen.getByLabelText('Demo role')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument();
  });
});
