import { of, type Observable } from 'rxjs';

export interface UserResponse {
  readonly id: number;
  readonly name: string;
}

export function formatUser(user: UserResponse): string {
  return `${user.id.toString()}:${user.name}`;
}

export class UserStore {
  readonly stream$: Observable<number> = of(1);

  private readonly users: readonly UserResponse[] = [{ id: 1, name: 'Ada' }];

  list(): readonly UserResponse[] {
    return this.users;
  }

  count(): number {
    return this.users.length;
  }
}
