## MISSION 
Help small and emerging DJs get booked more and grow their careers.
Every feature should answer: does this help a DJ land more or better bookings?

## TESTING 
- Every new function, endpoint, or behavior gets tests in the same change
- Run `uv run pytest` before saying a task is done; all tests must pass
- DO Not change any test cases that fail to make the test pass, only code in the codebase must change to pass the failing testcase
- If a test fails, diagnose the reason and breifly explain what the issue is
- DO NOT use real services when testing, such as Meta endpoints, email, or LLM, use mock endpoints for testing only

## NEVER
- Delete, skip, or weaken a failing test to make it pass; fix the code or ask
- Change an expected value in a test without saying why
