module.exports = {
  testEnvironment: 'node',
  testMatch: ['**/__tests__/**/*.test.js'],
  collectCoverageFrom: [
    'src/**/*.js',
    '!src/**/*.test.js'
  ],
  // Ensure server does not listen on port (supertest uses app directly)
  setupFiles: ['<rootDir>/src/__tests__/setup.js']
};
