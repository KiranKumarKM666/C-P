export default function TiltCard({ children, className = "" }) {
  return (
    <div className={`ff-card hover:-translate-y-0.5 ${className}`}>
      {children}
    </div>
  );
}
