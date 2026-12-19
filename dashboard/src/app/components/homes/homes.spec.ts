import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Homes } from './homes';

describe('Homes', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Homes],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  it('requests all homes', () => {
    const fixture = TestBed.createComponent(Homes);
    fixture.detectChanges();

    const request = TestBed.inject(HttpTestingController).expectOne('/homes');
    expect(request.request.method).toBe('GET');
    request.flush([]);
  });

  it('renders an add button', () => {
    const fixture = TestBed.createComponent(Homes);
    fixture.detectChanges();

    const button = (fixture.nativeElement as HTMLElement).querySelector('button');
    expect(button?.textContent?.trim()).toBe('+ Add');

    TestBed.inject(HttpTestingController).expectOne('/homes').flush([]);
  });
});
