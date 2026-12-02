import { Component, Input } from '@angular/core';
import { of } from 'rxjs';

export enum Status {
  Active,
  Inactive,
}

export interface UserDto {
  id: number;
}

export const anything: any = 42;

export const stream = of(1);

export function readToken(): string | null {
  return localStorage.getItem('token');
}

@Component({
  selector: 'zh-bad',
  templateUrl: './bad.html',
})
export class BadComponent {
  @Input() title = '';

  ready = true;

  items = [{ id: 1, name: 'first' }];
}

export default BadComponent;
